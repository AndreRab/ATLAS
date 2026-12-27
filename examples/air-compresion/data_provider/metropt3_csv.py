import csv
from collections.abc import Iterable
from datetime import datetime
from itertools import islice
from zoneinfo import ZoneInfo

from atlas.core.contracts import DataRecord

from ..schema import DIGITAL, SCHEMA, SIGNALS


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
    loaded_since = None
    previous = None
    reader = csv.reader(stream)
    header = next(reader, [])
    required = ["timestamp", *SIGNALS, *DIGITAL]
    missing = set(required) - set(header)
    if missing:
        raise ValueError(f"Missing MetroPT-3 columns: {sorted(missing)}")
    rows = islice(reader, start, start + limit)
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
                f"Invalid MetroPT-3 sample in {name} at row {reader.line_num}"
            ) from error

        loaded = payload["COMP"] == 0 and payload["DV_eletric"] == 1
        if not loaded:
            loaded_since = None
        elif loaded_since is None or not (
            0 < (timestamp - previous).total_seconds() <= max_gap_seconds
        ):
            loaded_since = timestamp
        previous = timestamp
        payload["loaded_seconds"] = (
            int((timestamp - loaded_since).total_seconds()) if loaded_since else 0
        )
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
