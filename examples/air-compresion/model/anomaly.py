from pathlib import Path

from pydantic import BaseModel, ConfigDict, PositiveInt

from atlas.core.contracts import DataRecord, ModelResult
from atlas.models.threshold import ThresholdModel, ThresholdSettings

from ..schema import SCHEMA


class AnomalySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    threshold_seconds: PositiveInt


class AnomalyModel:
    def __init__(self, settings: AnomalySettings, directory: Path) -> None:
        self.duration = ThresholdModel(
            ThresholdSettings(
                schema_id=SCHEMA.schema_id,
                field="loaded_seconds",
                upper_bound=settings.threshold_seconds,
            )
        )

    async def predict(self, data: DataRecord) -> ModelResult:
        result = await self.duration.predict(data)
        if result.status == "error":
            return result
        exceeded = result.payload["above_threshold"]
        return ModelResult(
            status="ok",
            model_id="metropt3_anomaly",
            payload={
                "status": "anomaly" if exceeded else "normal",
                "reason": "prolonged_loading" if exceeded else None,
                "loaded_seconds": result.payload["reading"],
                "threshold_seconds": self.duration.settings.upper_bound,
            },
        )
