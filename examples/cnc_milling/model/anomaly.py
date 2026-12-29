from math import isfinite
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from atlas.core.contracts import DataRecord, ModelResult
from examples.cnc_milling.schema import SCHEMA, SIGNALS


class AnomalySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thresholds: dict[str, Annotated[float, Field(ge=0, allow_inf_nan=False)]] = Field(
        min_length=1
    )

    @field_validator("thresholds")
    @classmethod
    def validate_signals(cls, thresholds: dict[str, float]) -> dict[str, float]:
        unknown = thresholds.keys() - SIGNALS.keys()
        if unknown:
            raise ValueError(f"Unknown CNC signals: {sorted(unknown)}")
        return thresholds


class AnomalyModel:
    def __init__(self, settings: AnomalySettings, directory: Path) -> None:
        self.thresholds = settings.thresholds

    async def predict(self, data: DataRecord) -> ModelResult:
        if data.schema_id != SCHEMA.schema_id:
            return ModelResult(
                status="error", model_id="cnc_anomaly", error="Invalid CNC schema"
            )

        metrics = []
        for name, threshold in self.thresholds.items():
            value = data.payload.get(name)
            if type(value) not in (int, float) or not isfinite(value):
                value = None
                status = "not_evaluated"
            else:
                status = "anomaly" if abs(value) > threshold else "normal"
            metrics.append(
                {
                    "name": name,
                    "measured_value": value,
                    "unit": SIGNALS[name],
                    "threshold_abs": threshold,
                    "status": status,
                    "reason": "missing_measurement" if value is None else None,
                }
            )

        statuses = {metric["status"] for metric in metrics}
        if "anomaly" in statuses:
            overall = "anomaly"
        elif len(statuses) > 1:
            overall = "partially_evaluated"
        else:
            overall = statuses.pop()
        return ModelResult(
            status="ok",
            model_id="cnc_anomaly",
            payload={"status": overall, "metrics": metrics},
        )
