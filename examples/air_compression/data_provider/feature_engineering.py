"""Causal MetroPT-3 features shared by notebook analysis and CSV replay."""

from collections import deque
from datetime import datetime, timedelta
from itertools import islice
from math import fsum, isfinite
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pandas as pd


def finite_reading(value: float | None) -> float | None:
    return value if value is not None and isfinite(value) else None


class CompressorFeatures:
    def __init__(self, max_gap_seconds: int = 15) -> None:
        self.max_gap_seconds = max_gap_seconds
        self.minute = deque()
        self.ten_minutes = deque()
        self.previous = None
        self.loaded_since = None
        self.total_loaded = 0.0

    def update(
        self,
        timestamp: datetime,
        pressure: float | None,
        current: float | None,
        loaded: bool,
    ) -> dict[str, float | None]:
        """Consume one observation. A valve state holds until the next sample."""
        if self.previous is not None:
            gap = (timestamp - self.previous).total_seconds()
            if not 0 < gap <= self.max_gap_seconds:
                self.minute.clear()
                self.ten_minutes.clear()
                self.loaded_since = None
                self.total_loaded = 0.0
            elif self.loaded_since is not None:
                self.total_loaded += gap
        self.previous = timestamp
        if not loaded:
            self.loaded_since = None
        elif self.loaded_since is None:
            self.loaded_since = timestamp

        minute_start = timestamp - timedelta(seconds=60)
        self.minute.append((timestamp, pressure, current))
        while len(self.minute) > 1 and self.minute[1][0] <= minute_start:
            self.minute.popleft()
        pressure_change = mean_current = None
        if self.minute[0][0] <= minute_start:
            earlier_pressure = self.minute[0][1]
            if pressure is not None and earlier_pressure is not None:
                pressure_change = finite_reading(pressure - earlier_pressure)
            currents = [
                value
                for _, _, value in islice(self.minute, 1, None)
                if value is not None
            ]
            if len(currents) == len(self.minute) - 1:
                mean_current = fsum(currents) / len(currents)

        duty_start = timestamp - timedelta(seconds=600)
        self.ten_minutes.append((timestamp, self.total_loaded, loaded))
        while len(self.ten_minutes) > 1 and self.ten_minutes[1][0] <= duty_start:
            self.ten_minutes.popleft()
        start, total_at_start, was_loaded = self.ten_minutes[0]
        duty_cycle = None
        if start <= duty_start:
            excess = (duty_start - start).total_seconds() if was_loaded else 0
            duty_cycle = (self.total_loaded - total_at_start - excess) / 600 * 100

        return {
            "loaded_seconds": int((timestamp - self.loaded_since).total_seconds())
            if self.loaded_since
            else 0,
            "pressure_change_60s": pressure_change,
            "motor_current_mean_60s": mean_current,
            "duty_cycle_10min": duty_cycle,
        }


def add_features(data: "pd.DataFrame", max_gap_seconds: int = 15) -> "pd.DataFrame":
    """Return a frame with derived columns, preserving the original row index."""
    state = CompressorFeatures(max_gap_seconds)
    inputs = data[["timestamp", "TP3", "Motor_current", "COMP", "DV_eletric"]]
    features = {
        "loaded_seconds": [],
        "pressure_change_60s": [],
        "motor_current_mean_60s": [],
        "duty_cycle_10min": [],
    }
    for timestamp, pressure, current, comp, valve in inputs.itertuples(
        index=False, name=None
    ):
        values = state.update(
            timestamp.to_pydatetime(),
            finite_reading(pressure),
            finite_reading(current),
            comp == 0 and valve == 1,
        )
        for key, value in values.items():
            features[key].append(value)
    return data.assign(**features)
