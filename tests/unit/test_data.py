import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from atlas.core.contracts import DataSchema
from atlas.data.providers import FixtureProvider


class FixtureProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_provider(self):
        provider = FixtureProvider(DataSchema(schema_id="empty", fields={}), [])
        self.assertEqual(await provider.get_history(2), [])
        with self.assertRaises(LookupError):
            await provider.get_current_state()
        with self.assertRaises(ValueError):
            await provider.get_history(-1)

    async def test_same_csv_provider_supports_distinct_schemas(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.csv"
            for name in ("temperature", "vibration"):
                with self.subTest(name=name):
                    schema = DataSchema(schema_id=name, fields={name: "text"})
                    path.write_text(
                        f"timestamp,{name}\n2026-01-01T00:00:00Z,first\n"
                        "2026-01-01T00:00:01Z,second\n"
                    )
                    provider = FixtureProvider.from_csv(path, schema, "fixture")
                    history = await provider.get_history(2)
                    self.assertEqual(
                        [record.payload[name] for record in history],
                        ["first", "second"],
                    )
                    self.assertEqual(await provider.get_current_state(), history[-1])
                    self.assertEqual(await provider.get_history(0), [])
                    self.assertEqual(provider.get_schema(), schema)
