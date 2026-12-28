import unittest
from datetime import datetime, timedelta
from importlib import import_module

import pandas as pd

features = import_module("examples.air-compresion.data_provider.feature_engineering")


class MetroPT3FeaturesTests(unittest.TestCase):
    def test_irregular_windows_and_gap(self):
        state = features.CompressorFeatures()
        start = datetime(2020, 7, 15)
        for seconds in range(0, 601, 10):
            sample = state.update(
                start + timedelta(seconds=seconds), seconds, seconds, seconds < 300
            )
            if seconds == 50:
                self.assertIsNone(sample["pressure_change_60s"])
            if seconds == 60:
                self.assertEqual(sample["motor_current_mean_60s"], 35)
                self.assertIsNone(sample["duty_cycle_10min"])
        self.assertEqual(sample["duty_cycle_10min"], 50)
        sample = state.update(start + timedelta(seconds=605), 605, 605, True)
        self.assertEqual(sample["pressure_change_60s"], 65)
        self.assertAlmostEqual(sample["duty_cycle_10min"], 295 / 600 * 100)
        sample = state.update(start + timedelta(seconds=621), 621, 621, True)
        self.assertEqual(sample["loaded_seconds"], 0)
        self.assertIsNone(sample["pressure_change_60s"])
        self.assertIsNone(sample["motor_current_mean_60s"])
        self.assertIsNone(sample["duty_cycle_10min"])

    def test_replay_slice_uses_prior_rows_and_matches_dataframe(self):
        reader = import_module("examples.air-compresion.data_provider.metropt3_csv")
        data = pd.DataFrame(
            0, index=range(0, 620, 10), columns=[*reader.SIGNALS, *reader.DIGITAL]
        )
        data["timestamp"] = pd.date_range("2020-07-15", periods=len(data), freq="10s")
        data["DV_eletric"] = 1
        data["TP3"] = data.index
        data["Motor_current"] = 5
        expected = features.add_features(data)
        records = reader.read_records(
            data.to_csv().splitlines(), "test.csv", 1, first_sample=61
        )
        self.assertEqual(
            records[0].payload, expected.drop(columns="timestamp").loc[600].to_dict()
        )
        self.assertEqual(records[0].payload["loaded_seconds"], 600)
        self.assertEqual(records[0].payload["duty_cycle_10min"], 100)
