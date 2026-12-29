from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.core.contracts import DataRecord, ModelResult
from examples.lpbf.schema import SCHEMA, SIGNALS

SignalName = Literal["x_position", "y_position", "laser_power", "scan_speed"]


class AnomalySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thresholds: dict[SignalName, Annotated[float, Field(ge=0, allow_inf_nan=False)]]


class AnomalyModel:
    def __init__(self, settings: AnomalySettings, directory: Path) -> None:
        self.thresholds = settings.thresholds

    async def predict(self, data: DataRecord) -> ModelResult:
        if data.schema_id != SCHEMA.schema_id:
            return ModelResult(
                status="error", model_id="lpbf_anomaly", error="Invalid schema"
            )
        metrics = []
        for name, signal in SIGNALS.items():
            pair = data.payload[name]
            command, measured = pair["command"], pair["measured"]
            threshold = self.thresholds.get(name)
            difference = (
                command - measured
                if command is not None and measured is not None
                else None
            )
            absolute = abs(difference) if difference is not None else None
            reason = None
            if absolute is None:
                status, reason = "not_evaluated", "missing_measurement"
            elif threshold is None:
                status, reason = "not_evaluated", "threshold_not_configured"
            else:
                status = "anomaly" if absolute > threshold else "normal"
            metrics.append(
                {
                    "name": name,
                    "command_value": command,
                    "measured_value": measured,
                    "difference": difference,
                    "absolute_difference": absolute,
                    "unit": signal,
                    "threshold_abs": threshold,
                    "status": status,
                    "reason": reason,
                }
            )
        statuses = {metric["status"] for metric in metrics}
        if "anomaly" in statuses:
            overall = "anomaly"
        elif statuses == {"normal"}:
            overall = "normal"
        elif "normal" in statuses:
            overall = "partially_evaluated"
        else:
            overall = "not_evaluated"
        return ModelResult(
            status="ok",
            model_id="lpbf_anomaly",
            payload={
                "status": overall,
                "thresholds_configured": bool(self.thresholds),
                "difference_definition": "command_value - measured_value",
                "metrics": metrics,
            },
        )
