"""Reference numeric threshold model."""

from pydantic import BaseModel, ConfigDict, FiniteFloat

from atlas.core.contracts import DataRecord, ModelResult


class ThresholdSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    upper_bound: FiniteFloat
    schema_id: str


class ThresholdModel:
    def __init__(self, settings: ThresholdSettings) -> None:
        self.settings = settings

    async def predict(self, data: DataRecord) -> ModelResult:
        value = data.payload.get(self.settings.field)
        if data.schema_id != self.settings.schema_id or type(value) not in (int, float):
            return ModelResult(
                status="error", model_id="threshold", error="Incompatible reading"
            )
        return ModelResult(
            status="ok",
            model_id="threshold",
            payload={
                "reading": value,
                "above_threshold": value > self.settings.upper_bound,
            },
        )
