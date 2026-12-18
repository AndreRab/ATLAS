"""LPBF telemetry and command-to-measurement diagnostics."""

import asyncio
import csv
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import chain, islice
from math import isfinite
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas.core.contracts import DataRecord, DataSchema, ModelResult, ToolResult
from atlas.data.providers import ReplayProvider
from atlas.reasoning.execution import Tool


@dataclass(frozen=True)
class Signal:
    offset: int
    unit: str


SIGNALS = {
    "x_position": Signal(2, "mm"),
    "y_position": Signal(3, "mm"),
    "laser_power": Signal(4, "W"),
    "scan_speed": Signal(5, "mm/s"),
}
SCHEMA = DataSchema(
    schema_id="nist_ams_100_69",
    fields={"build_time_us": "integer"} | {key: "command_measured" for key in SIGNALS},
    units={"build_time_us": "µs"}
    | {key: signal.unit for key, signal in SIGNALS.items()},
)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReplaySettings(Settings):
    dataset: Path | None = None
    datasets: list[Path] = Field(default_factory=list, max_length=32)
    dataset_directory: Path | None = None
    samples: int | None = Field(default=None, ge=1, le=100_000)

    @model_validator(mode="after")
    def validate_sources(self):
        if (
            sum(
                (
                    self.dataset is not None,
                    bool(self.datasets),
                    self.dataset_directory is not None,
                )
            )
            != 1
        ):
            raise ValueError("Set one of dataset, datasets or dataset_directory")
        return self


def optional_number(raw: str) -> float | None:
    if not raw.strip():
        return None
    value = float(raw)
    return value if isfinite(value) else None


def read_records(
    stream: Iterable[str], name: str, limit: int | None
) -> list[DataRecord]:
    records = []
    origin = datetime.now(UTC)
    for index, row in enumerate(islice(csv.reader(stream), limit), 1):
        try:
            timestamp = Decimal(row[1])
            if (
                not timestamp.is_finite()
                or timestamp.copy_abs() > timedelta.max.days * 86_400_000_000
                or timestamp != timestamp.to_integral_value()
            ):
                raise ValueError("Expected a whole number of microseconds")
            build_time = int(timestamp)
            payload = {"build_time_us": build_time}
            payload.update(
                {
                    key: {
                        "command": optional_number(row[signal.offset]),
                        "measured": optional_number(row[signal.offset + 4]),
                    }
                    for key, signal in SIGNALS.items()
                }
            )
            records.append(
                DataRecord(
                    source_id=name,
                    schema_id=SCHEMA.schema_id,
                    timestamp=origin + timedelta(microseconds=build_time),
                    payload=payload,
                )
            )
        except (IndexError, ValueError, ArithmeticError) as error:
            raise ValueError(
                f"Invalid LPBF CSV sample in {name} at row {index}"
            ) from error
    if not records:
        raise ValueError(f"LPBF CSV {name} has no samples")
    return records


def natural_order(path: Path) -> tuple:
    parts = re.split(r"([0-9]+)", path.name.casefold())
    return tuple(
        int(part) if index % 2 else part for index, part in enumerate(parts)
    ), path.name


def read_streams(settings: ReplaySettings, directory: Path) -> list[list[DataRecord]]:
    if settings.dataset_directory is not None:
        folder = directory / settings.dataset_directory
        datasets = sorted(
            (
                path
                for path in folder.iterdir()
                if path.is_file() and path.suffix.lower() == ".csv"
            ),
            key=natural_order,
        )
    else:
        datasets = (
            [settings.dataset] if settings.dataset is not None else settings.datasets
        )
    if not datasets:
        raise ValueError("The LPBF replay directory contains no CSV files")
    streams = []
    for dataset in datasets:
        path = directory / dataset
        with path.open(encoding="utf-8-sig", newline="") as stream:
            streams.append(read_records(stream, path.name, settings.samples))
    return streams


class LPBFReplayProvider(ReplayProvider):
    def __init__(self, settings: ReplaySettings, directory: Path) -> None:
        self.settings = settings
        self.directory = directory.resolve()
        streams = read_streams(settings, self.directory)
        super().__init__(SCHEMA, streams[0], queued=streams[1:])

    async def start(self, first: int, rate: float = 1) -> dict:
        if self.settings.dataset_directory is None:
            return await super().start(first, rate)
        try:
            streams = await asyncio.to_thread(
                read_streams, self.settings, self.directory
            )
        except (OSError, UnicodeError, csv.Error) as error:
            raise ValueError("Could not read the LPBF CSV queue") from error
        return self._start(
            first,
            rate,
            tuple(chain.from_iterable(streams)),
            tuple(stream[0].source_id for stream in streams),
        )


SignalName = Literal["x_position", "y_position", "laser_power", "scan_speed"]


class AnomalySettings(Settings):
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
                    "unit": signal.unit,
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


class Diagnostics:
    def __init__(self, resources) -> None:
        self.provider = resources.data_provider
        self.model = resources.model
        if (
            self.provider is None
            or self.provider.get_schema().schema_id != SCHEMA.schema_id
        ):
            raise ValueError("LPBF diagnostics requires a NIST replay provider")
        if self.model is None:
            raise ValueError("LPBF diagnostics requires an anomaly model")

    async def execute(self, context, arguments):
        record = await self.provider.get_current_state()
        result = await self.model.predict(record)
        for key in ("laser_power", "scan_speed"):
            pair = record.payload[key]
            if pair["measured"] is not None:
                context.metric(
                    f"lpbf.{key}",
                    pair["measured"],
                    SIGNALS[key].unit,
                    {"source": record.source_id},
                )
        return ToolResult(
            status=result.status,
            payload={
                "source": record.source_id,
                "sample": record.payload,
                "diagnostics": result.payload,
            },
            error=result.error,
        )


class History:
    def __init__(self, resources) -> None:
        self.provider = resources.data_provider
        if self.provider is None:
            raise ValueError("LPBF history requires a replay provider")

    async def execute(self, context, arguments):
        records = await self.provider.get_history(10)
        return ToolResult(status="ok", payload=[record.payload for record in records])


class LPBFPlugin:
    def register(self, registries) -> None:
        registries.providers.register("nist_csv", LPBFReplayProvider, ReplaySettings)
        registries.models.register("lpbf_anomaly", AnomalyModel, AnomalySettings)
        registries.tools.register(
            "lpbf_diagnostics",
            lambda _, r: Tool(
                Diagnostics(r),
                Settings,
                lambda _: {},
            ),
            Settings,
        )
        registries.tools.register(
            "lpbf_history",
            lambda _, r: Tool(
                History(r),
                Settings,
                lambda _: {},
            ),
            Settings,
        )
