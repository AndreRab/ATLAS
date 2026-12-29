import csv
from collections.abc import Iterable
from datetime import datetime
from itertools import islice
from math import isfinite
from zoneinfo import ZoneInfo

from atlas.core.contracts import DataRecord
from examples.cnc_milling.schema import SCHEMA

# The fixture has local timestamps without a UTC offset.
MACHINE_ZONE = ZoneInfo("Europe/Berlin")

COLUMNS = {
    "spindle_speed": "Spindle_speed",
    "spindle_active_power": "Spindle_smoothed_active_power",
    "spindle_torque": "Spindle_smoothed_torque",
    "x_axis_feed": "X-axis_feed",
    "y_axis_feed": "Y-axis_feed",
    "z_axis_feed": "Z-axis_feed",
    "tool_id": "Tool_ID",
    "process_phase": "Label_06",
    "program_line_number": "Program_line_number",
    "program_status": "Program_status",
}


def parse_value(raw: str, field_type: str) -> str | float | int | None:
    raw = raw.strip()
    if not raw or raw.lower() == "nan":
        return None
    if field_type == "string":
        return raw
    value = float(raw)
    if not isfinite(value):
        return None
    if field_type == "integer":
        if not value.is_integer():
            raise ValueError("Expected an integer code")
        return int(value)
    return value


def read_records(
    stream: Iterable[str], name: str, limit: int | None
) -> list[DataRecord]:
    reader = csv.DictReader(stream)
    missing = {"time", *COLUMNS.values()} - set(reader.fieldnames or ())
    if missing:
        raise ValueError(f"Missing CNC CSV columns in {name}: {sorted(missing)}")

    records = []
    for row in islice(reader, limit):
        try:
            if None in row.values():
                raise ValueError("Incomplete CSV row")
            timestamp = datetime.fromisoformat(row["time"])
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=MACHINE_ZONE)
            payload = {
                field: parse_value(row[column], SCHEMA.fields[field])
                for field, column in COLUMNS.items()
            }
            records.append(
                DataRecord(
                    source_id=name,
                    schema_id=SCHEMA.schema_id,
                    timestamp=timestamp,
                    payload=payload,
                )
            )
        except ValueError as error:
            raise ValueError(
                f"Invalid CNC CSV sample in {name} at row {reader.line_num}"
            ) from error
    if not records:
        raise ValueError(f"CNC CSV {name} has no samples")
    return records
