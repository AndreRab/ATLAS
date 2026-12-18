"""Synthetic bearing monitor with interchangeable providers and models."""

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from atlas.core.contracts import DataRecord, DataSchema, ModelResult, ToolResult
from atlas.data.providers import ReplayProvider
from atlas.models.threshold import ThresholdSettings
from atlas.reasoning.execution import Tool

BEARING = DataSchema(
    schema_id="bearing", fields={"vibration": "number"}, units={"vibration": "mm/s"}
)


class ReadingSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    readings: list[FiniteFloat] = Field(min_length=1, max_length=100)


class SnapshotSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reading: FiniteFloat


class SnapshotProvider:
    """Alternative provider exposing only the latest synthetic observation."""

    def __init__(self, settings: SnapshotSettings, directory) -> None:
        self.record = DataRecord(
            source_id="alternate",
            schema_id=BEARING.schema_id,
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            payload={"vibration": settings.reading},
        )

    def get_schema(self):
        return BEARING

    async def get_current_state(self):
        return self.record

    async def get_history(self, limit):
        if limit < 0:
            raise ValueError("History limit must be nonnegative")
        return [self.record] if limit else []


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


def fixture(settings: ReadingSettings, directory) -> ReplayProvider:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return ReplayProvider(
        BEARING,
        [
            DataRecord(
                source_id="fixture",
                timestamp=start + timedelta(seconds=index),
                schema_id=BEARING.schema_id,
                payload={"vibration": reading},
            )
            for index, reading in enumerate(settings.readings)
        ],
    )


class DistanceModel:
    def __init__(self, settings: ThresholdSettings) -> None:
        self.settings = settings

    async def predict(self, data):
        value = data.payload.get(self.settings.field)
        if data.schema_id != self.settings.schema_id or type(value) not in (int, float):
            return ModelResult(
                status="error", model_id="distance", error="Incompatible reading"
            )
        return ModelResult(
            status="ok",
            model_id="distance",
            payload={
                "reading": value,
                "above_threshold": abs(value) > self.settings.upper_bound,
            },
        )


class Diagnostics:
    def __init__(self, resources) -> None:
        self.provider = resources.data_provider
        self.model = resources.model
        if self.provider is None or self.model is None:
            raise ValueError("Diagnostics requires a data provider and model")

    async def execute(self, context, arguments):
        data = await self.provider.get_current_state()
        result = await self.model.predict(data)
        context.metric(
            "bearing.vibration",
            data.payload["vibration"],
            "mm/s",
            {"source": data.source_id},
        )
        return ToolResult(
            status=result.status,
            payload={
                "model": result.model_id,
                "source": data.source_id,
                "diagnostics": result.payload,
            },
            error=result.error,
        )


class MaintenancePlugin:
    def register(self, registries) -> None:
        registries.providers.register("bearing_fixture", fixture, ReadingSettings)
        registries.providers.register(
            "bearing_alternate",
            SnapshotProvider,
            SnapshotSettings,
        )
        registries.models.register(
            "distance", lambda settings, _: DistanceModel(settings), ThresholdSettings
        )
        registries.tools.register(
            "bearing_diagnostics",
            lambda _, resources: Tool(
                Diagnostics(resources),
                NoArguments,
                lambda _: {},
            ),
            NoArguments,
        )
