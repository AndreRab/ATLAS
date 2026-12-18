import asyncio
import unittest
from threading import Event

from pydantic import BaseModel

from atlas.core.contracts import ExecutionContext, ToolResult
from atlas.core.tools import Tool
from atlas.reasoning.execution import SyncTool, ToolExecutor


class NumberArguments(BaseModel):
    value: int


class ExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_validation_execution_failures_and_sink_degradation(self):
        class Failure:
            def emit_metric(self, metric, context):
                raise OSError("Sink unavailable")

        class ToolImplementation:
            async def execute(self, context, arguments):
                if arguments["value"] < 0:
                    raise RuntimeError("private diagnostic detail")
                return ToolResult(status="ok", payload=arguments["value"])

        context = ExecutionContext(request_id="r", session_id="s")
        context.use_analytics(Failure())
        executor = ToolExecutor(1, 1)
        self.addAsyncCleanup(executor.close)
        tool = Tool(
            ToolImplementation(), NumberArguments, lambda query: {"value": query}
        )
        self.assertEqual(
            (await executor.execute("tool", tool, "3", context)).payload, 3
        )
        self.assertEqual(
            (await executor.execute("tool", tool, "x", context)).error,
            "Invalid tool arguments or result",
        )
        self.assertEqual(
            (await executor.execute("tool", tool, "-1", context)).error,
            "Tool execution failed",
        )

    async def test_timed_out_sync_worker_holds_its_slot(self):
        entered, release = Event(), Event()

        def run(query):
            entered.set()
            release.wait(5)
            return query

        executor = ToolExecutor(1, 0.1)
        context = ExecutionContext(request_id="r", session_id="s")

        class QuickTool:
            async def execute(self, context, arguments):
                return ToolResult(status="ok", payload=arguments["query"])

        try:
            result = await executor.execute(
                "blocking", Tool(SyncTool(run)), "first", context
            )
            self.assertTrue(entered.is_set())
            self.assertEqual(result.error, "Tool timed out")
            result = await executor.execute(
                "quick", Tool(QuickTool()), "second", context
            )
            self.assertEqual(result.error, "Tool timed out")
        finally:
            release.set()
            await executor.close()
        result = await executor.execute("quick", Tool(QuickTool()), "third", context)
        self.assertEqual(result.payload, "third")

    async def test_timed_out_async_worker_is_cancelled(self):
        cancelled = asyncio.Event()

        class WaitingTool:
            async def execute(self, context, arguments):
                try:
                    await asyncio.sleep(10)
                finally:
                    cancelled.set()

        executor = ToolExecutor(1, 0.01)
        self.addAsyncCleanup(executor.close)
        context = ExecutionContext(request_id="r", session_id="s")
        result = await executor.execute(
            "waiting", Tool(WaitingTool()), "query", context
        )
        self.assertEqual(result.error, "Tool timed out")
        await asyncio.wait_for(cancelled.wait(), 1)
