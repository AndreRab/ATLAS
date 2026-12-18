import unittest
from datetime import UTC, datetime

from pydantic import BaseModel, Field, ValidationError

from atlas.core.config import AtlasConfig
from atlas.core.contracts import DataRecord
from atlas.core.registry import Registry


class Settings(BaseModel):
    count: int = Field(gt=0)


class AtlasTests(unittest.TestCase):
    def test_registry_validates_registration_and_settings(self):
        registry = Registry[int, int]()
        registry.register(
            "counter", lambda config, offset: config.count + offset, Settings
        )
        self.assertEqual(registry.create("counter", {"count": 2}, 10), 12)
        with self.assertRaisesRegex(ValueError, "already registered"):
            registry.register("counter", lambda config, offset: 0, Settings)
        with self.assertRaisesRegex(ValueError, "Unknown component"):
            registry.create("missing", {}, 0)
        with self.assertRaises(ValidationError):
            registry.create("counter", {"count": 0}, 0)

    def test_config_validates_active_agent_and_references(self):
        config = {
            "schema_version": 1,
            "agents": {"main": {"type": "workflow"}},
            "active_agent": "main",
            "tools": {"state": {"type": "state"}},
            "bundles": {"monitor": {"description": "Monitor", "tools": ["state"]}},
        }
        self.assertEqual(
            AtlasConfig.model_validate(config).agents["main"].type, "workflow"
        )
        for overrides, error in (
            ({"active_agent": "missing"}, "Unknown active agent"),
            ({"tools": {}}, "unknown tools"),
            (
                {
                    "tools": {
                        "state": {"type": "state", "dependencies": {"model": "missing"}}
                    }
                },
                "unknown model",
            ),
        ):
            with (
                self.subTest(error=error),
                self.assertRaisesRegex(ValidationError, error),
            ):
                AtlasConfig.model_validate(config | overrides)

    def test_record_round_trips_json(self):
        record = DataRecord(
            source_id="fixture",
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            schema_id="temperature",
            payload={"reading": 23.5, "warning": None},
        )
        self.assertEqual(
            DataRecord.model_validate_json(record.model_dump_json()), record
        )
