import csv
from collections.abc import Iterable
from datetime import datetime
from itertools import islice
from zoneinfo import ZoneInfo

from atlas.core.contracts import DataRecord
from examples.air_compression.data_provider.feature_engineering import (
    CompressorFeatures,
    finite_reading,
)
from examples.air_compression.schema import DIGITAL, SCHEMA, SIGNALS


def analog_reading(raw: str) -> float | None:
    return finite_reading(float(raw)) if raw.strip() else None


def binary_reading(raw: str, column: str) -> int:
    value = float(raw)
    if value not in (0, 1):
        raise ValueError(f"Invalid binary reading for {column}")
    return int(value)


def read_records(
    stream: Iterable[str],
    name: str,
    limit: int,
    *,
    first_sample: int = 1,
    max_gap_seconds: int = 15,
) -> list[DataRecord]:
    """Compute observed load duration in CSV order so replay seeks are deterministic."""
    start = first_sample - 1
    zone = ZoneInfo("Europe/Lisbon")
    records = []
    features = CompressorFeatures(max_gap_seconds)
    reader = csv.reader(stream)
    header = next(reader, [])
    required = ["timestamp", *SIGNALS, *DIGITAL]
    missing = set(required) - set(header)
    if missing:
        raise ValueError(f"Missing MetroPT-3 columns: {sorted(missing)}")
    # Warm up on earlier rows without keeping them in the replay queue.
    positions = [
        header.index(key)
        for key in ("timestamp", "TP3", "Motor_current", "COMP", "DV_eletric")
    ]
    for index, values in enumerate(islice(reader, start + limit)):
        try:
            raw_time, pressure, current, comp, valve = (values[i] for i in positions)
            timestamp = datetime.fromisoformat(raw_time)
            comp_state = binary_reading(comp, "COMP")
            valve_state = binary_reading(valve, "DV_eletric")
            derived = features.update(
                timestamp,
                analog_reading(pressure),
                analog_reading(current),
                comp_state == 0 and valve_state == 1,
            )
            if index < start:
                continue
            row = dict(zip(header, values, strict=True))
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=zone)
            payload = {key: analog_reading(row[key]) for key in SIGNALS}
            payload.update({key: binary_reading(row[key], key) for key in DIGITAL})
        except (ValueError, IndexError) as error:
            raise ValueError(
                f"Invalid MetroPT-3 sample in {name} at row {reader.line_num}: {error}"
            ) from error

        payload.update(derived)
        records.append(
            DataRecord(
                source_id=name,
                schema_id=SCHEMA.schema_id,
                timestamp=timestamp,
                payload=payload,
            )
        )
    if not records:
        raise ValueError(f"No MetroPT-3 samples in {name} from row {first_sample}")
    return records
