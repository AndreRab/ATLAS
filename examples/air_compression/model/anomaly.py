from pathlib import Path

from pydantic import BaseModel, ConfigDict, PositiveInt

from atlas.core.contracts import DataRecord, ModelResult
from atlas.models.threshold import ThresholdModel, ThresholdSettings
from examples.air_compression.schema import SCHEMA


class AnomalySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    threshold_seconds: PositiveInt
    isolation_forest_path: Path | None = None


class AnomalyModel:
    def __init__(self, settings: AnomalySettings, directory: Path) -> None:
        self.forest = None
        self.forest_enabled = settings.isolation_forest_path is not None
        if settings.isolation_forest_path is not None:
            path = directory / settings.isolation_forest_path
            if path.is_file():
                from examples.air_compression.model.isolation_forest import (
                    IsolationForestModel,
                )

                self.forest = IsolationForestModel(path)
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
        payload = {
            "status": "anomaly" if exceeded else "normal",
            "reason": "prolonged_loading" if exceeded else None,
            "loaded_seconds": result.payload["reading"],
            "threshold_seconds": self.duration.settings.upper_bound,
        }
        if self.forest_enabled:
            payload["isolation_forest"] = (
                self.forest.predict(data.payload)
                if self.forest is not None
                else {"status": "not_evaluated", "reason": "missing_model"}
            )
        return ModelResult(
            status="ok",
            model_id="metropt3_anomaly",
            payload=payload,
        )
