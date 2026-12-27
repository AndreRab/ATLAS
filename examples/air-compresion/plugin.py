"""MetroPT-3 replay and current sample reporting."""

import csv
from datetime import datetime
from itertools import islice
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from atlas.core.contracts import BaseDataProvider, DataRecord, ToolResult
from atlas.core.plugins import Registries
from atlas.core.tools import Tool
from atlas.data.replay import ReplayProvider

from .schema import DIGITAL, SCHEMA, SIGNALS


class ReplaySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: Path
    first_sample: int = Field(default=1, ge=1)
    samples: int = Field(ge=1, le=100_000)
    max_gap_seconds: int = Field(default=15, ge=1)


def create_replay(settings: ReplaySettings, directory: Path) -> ReplayProvider:
    path = directory / settings.dataset
    start = settings.first_sample - 1
    zone = ZoneInfo("Europe/Lisbon")
    records = []
    loaded_since = None
    previous = None
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, [])
        required = ["timestamp", *SIGNALS, *DIGITAL]
        missing = set(required) - set(header)
        if missing:
            raise ValueError(f"Missing MetroPT-3 columns: {sorted(missing)}")
        rows = islice(reader, start, start + settings.samples)
        for values in rows:
            try:
                row = dict(zip(header, values, strict=True))
                timestamp = datetime.fromisoformat(row["timestamp"])
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=zone)
                payload = {key: float(row[key]) for key in SIGNALS}
                for key in DIGITAL:
                    value = float(row[key])
                    if value not in (0, 1):
                        raise ValueError(f"Invalid binary reading for {key}")
                    payload[key] = int(value)
            except ValueError as error:
                raise ValueError(
                    f"Invalid MetroPT-3 sample in {path.name} at row {reader.line_num}"
                ) from error

            loaded = payload["COMP"] == 0 and payload["DV_eletric"] == 1
            if not loaded:
                loaded_since = None
            elif loaded_since is None or not (
                0 < (timestamp - previous).total_seconds() <= settings.max_gap_seconds
            ):
                loaded_since = timestamp
            previous = timestamp
            payload["loaded_seconds"] = (
                int((timestamp - loaded_since).total_seconds()) if loaded_since else 0
            )
            records.append(
                DataRecord(
                    source_id=path.name,
                    schema_id=SCHEMA.schema_id,
                    timestamp=timestamp,
                    payload=payload,
                )
            )
    return ReplayProvider(SCHEMA, records)


class SnapshotSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Snapshot:
    def __init__(self, provider: BaseDataProvider | None) -> None:
        if provider is None or provider.get_schema().schema_id != SCHEMA.schema_id:
            raise ValueError("MetroPT-3 snapshot requires a MetroPT-3 provider")
        self.provider = provider

    async def execute(self, context, arguments):
        record = await self.provider.get_current_state()
        for key in ("loaded_seconds", "TP3", "Motor_current"):
            context.metric(f"metropt3.{key}", record.payload[key], SCHEMA.units[key])
        return ToolResult(
            payload={"record": record.model_dump(mode="json"), "units": SCHEMA.units}
        )


class MetroPT3Plugin:
    def register(self, registries: Registries) -> None:
        registries.providers.register("metropt3_csv", create_replay, ReplaySettings)
        registries.tools.register(
            "metropt3_snapshot",
            lambda _, r: Tool(Snapshot(r.data_provider), SnapshotSettings, lambda _: {}),
            SnapshotSettings,
        )
