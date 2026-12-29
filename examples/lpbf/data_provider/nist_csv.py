import csv
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import islice
from math import isfinite

from atlas.core.contracts import DataRecord
from examples.lpbf.schema import SCHEMA

OFFSETS = {"x_position": 2, "y_position": 3, "laser_power": 4, "scan_speed": 5}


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
                        "command": optional_number(row[offset]),
                        "measured": optional_number(row[offset + 4]),
                    }
                    for key, offset in OFFSETS.items()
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
