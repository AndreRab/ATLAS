import unittest
from datetime import UTC, datetime

from atlas.core.contracts import DataRecord, DataSchema
from atlas.data.replay import ReplayProvider


class ReplayTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_reload_preserves_the_active_run(self):
        schema = DataSchema(schema_id="test", fields={})
        record = DataRecord(
            source_id="fixture",
            timestamp=datetime.now(UTC),
            schema_id="test",
            payload={},
        )
        streams = [[record]]

        async def load_queue():
            return streams

        provider = ReplayProvider(schema, [record], load_queue=load_queue)
        run = (await provider.start(1))["run"]
        streams.clear()

        with self.assertRaisesRegex(ValueError, "at least one sample"):
            await provider.start(1)
        self.assertEqual(provider.status()["run"], run)
        self.assertEqual(provider.steps(1, 1), [{"step": 1, "record": record}])
