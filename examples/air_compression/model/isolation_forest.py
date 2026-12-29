"""Fit and score the same ordered set of MetroPT-3 features."""

from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest

FEATURES = [
    "TP2",
    "TP3",
    "Motor_current",
    "Oil_temperature",
    "DV_pressure",
    "loaded_seconds",
    "pressure_change_60s",
    "motor_current_mean_60s",
    "duty_cycle_10min",
]


def train_model(training: pd.DataFrame, contamination: float = 0.01) -> IsolationForest:
    model = IsolationForest(
        n_estimators=100, contamination=contamination, random_state=42
    )
    return model.fit(training[FEATURES])


def save_model(model: IsolationForest, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        artifact = Path(temp) / path.name
        joblib.dump(model, artifact, compress=3)
        artifact.replace(path)


class IsolationForestModel:
    def __init__(self, path: Path) -> None:
        self.model = joblib.load(path)
        if not isinstance(self.model, IsolationForest) or list(self.model.feature_names_in_) != FEATURES:
            raise ValueError("Incompatible MetroPT-3 Isolation Forest artifact")

    def predict(self, sample: dict) -> dict:
        values = [sample.get(key) for key in FEATURES]
        if any(type(value) not in (int, float) or not isfinite(value) for value in values):
            return {"status": "not_evaluated", "reason": "missing_features"}
        frame = pd.DataFrame([values], columns=FEATURES)
        score = float(self.model.decision_function(frame)[0])
        return {"status": "anomaly" if score < 0 else "normal", "score": score}
