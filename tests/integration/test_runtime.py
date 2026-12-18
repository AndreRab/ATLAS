import asyncio
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import BaseModel

from atlas.application.conversations import ConversationBusy
from atlas.bootstrap.runtime import Atlas
from atlas.core.config import AnalyticsConfig, AtlasConfig
from atlas.core.contracts import AgentResponse, ExecutionContext, Metric
from atlas.infrastructure.analytics import SQLiteAnalytics


class Settings(BaseModel):
    pass


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_rolls_back_owned_components(self):
        closed = []

        class Provider:
            def close(self):
                closed.append("provider")

        def broken(*args):
            raise OSError("fixture failure")

        class Plugin:
            def register(self, registries):
                registries.providers.register(
                    "fixture", lambda *_: Provider(), Settings
                )
                registries.agents.register("broken", broken, Settings)

        config = AtlasConfig.model_validate(
            {
                "schema_version": 1,
                "plugins": ["test"],
                "data_providers": {"data": {"type": "fixture"}},
                "agents": {"main": {"type": "broken"}},
                "active_agent": "main",
            }
        )
        with self.assertRaisesRegex(OSError, "fixture failure"):
            async with Atlas(config, Path.cwd(), {"test": Plugin()}):
                self.fail("Startup should have failed")
        self.assertEqual(closed, ["provider"])

    async def test_concurrent_requests_cannot_mutate_the_same_conversation(self):
        entered = asyncio.Event()
        release = asyncio.Event()

        class Agent:
            async def run(self, request, context):
                if request.query == "hold":
                    entered.set()
                    await release.wait()
                return AgentResponse(status="ok", answer=str(len(request.history)))

        class Plugin:
            def register(self, registries):
                registries.agents.register("fixture", lambda *_: Agent(), Settings)

        config = AtlasConfig.model_validate(
            {
                "schema_version": 1,
                "plugins": ["test"],
                "agents": {"main": {"type": "fixture"}},
                "active_agent": "main",
            }
        )
        with TemporaryDirectory() as directory:
            async with Atlas(config, Path(directory), {"test": Plugin()}) as runtime:
                conversations = runtime.conversations
                first = (await conversations.invoke("first", None))["conversation_id"]
                second = (await conversations.invoke("second", None))["conversation_id"]
                active = asyncio.create_task(conversations.invoke("hold", first))
                try:
                    await asyncio.wait_for(entered.wait(), 1)
                    with self.assertRaises(ConversationBusy):
                        await conversations.invoke("conflicting", first)
                    with self.assertRaises(ConversationBusy):
                        conversations.delete(first)
                    result = await conversations.invoke("independent", second)
                    self.assertEqual(result["response"], "2")
                finally:
                    release.set()
                    await active

    def test_metrics_enforce_retention_scope_and_capacity(self):
        with TemporaryDirectory() as directory:
            sink = SQLiteAnalytics(
                Path(directory) / "metrics.sqlite", AnalyticsConfig(capacity=100)
            )
            self.addCleanup(sink.close)
            first = ExecutionContext(request_id="one", session_id="first")
            second = ExecutionContext(request_id="two", session_id="second")
            for number in range(110):
                context = first if number % 2 == 0 else second
                sink.emit_metric(
                    Metric(
                        name="test",
                        timestamp=datetime.now(UTC),
                        value=number,
                        tags={"token": "hidden", "status": "ok"},
                    ),
                    context,
                )
            sink.emit_metric(
                Metric(
                    name="test",
                    timestamp=datetime.now(UTC) - timedelta(days=40),
                    value=-1,
                ),
                first,
            )
            rows = sink.points("test", None, None, 500)
            self.assertEqual(len(rows), 100)
            self.assertEqual(rows[0]["value"], 10)
            latest = sink.points("test", "first", None, 2)
            self.assertEqual([row["value"] for row in latest], [106, 108])
            previous = sink.points("test", "first", None, 2, latest[0]["id"])
            self.assertEqual([row["value"] for row in previous], [102, 104])
            tags = sink.db.execute("SELECT tags FROM atlas_metrics LIMIT 1").fetchone()[
                0
            ]
            self.assertNotIn("hidden", tags)
