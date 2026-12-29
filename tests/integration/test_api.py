import csv
import json
import os
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
import yaml
from fastapi.testclient import TestClient
from openai import AsyncOpenAI
from pydantic import BaseModel

from atlas.core.contracts import AgentResponse
from atlas.interfaces.http import create_app
from examples.air_compression.model import isolation_forest as forest
from examples.air_compression.schema import DIGITAL, SIGNALS
from examples.serve import application

ROOT = Path(__file__).resolve().parents[2]


def isolated_config(destination: Path, profile: str = "lpbf", **overrides) -> Path:
    source = ROOT / "examples" / profile / "config.yaml"
    config = yaml.safe_load(source.read_text())
    for agent in config["agents"].values():
        prompts = agent["settings"].get("prompts", {})
        for key, path in prompts.items():
            prompts[key] = str(source.parent / path)
    for provider in config.get("data_providers", {}).values():
        settings = provider["settings"]
        if "dataset" in settings:
            settings["dataset"] = str((source.parent / settings["dataset"]).resolve())
        if "dataset_directory" in settings:
            fixture_dir = source.parent / settings.pop("dataset_directory")
            settings["dataset"] = str(fixture_dir / "L0001.csv")
    config.update(database=str(destination / "chat.sqlite3"), **overrides)
    path = destination / "config.yaml"
    path.write_text(yaml.safe_dump(config))
    return path


class APIIntegration(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.completions = []
        self.selected_bundle = "diagnostics"
        self.enterContext(patch("examples.serve.ROOT", self.directory))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "ATLAS_LLM_MODEL": "test-model",
                    "ATLAS_LLM_BASE_URL": "https://llm.example.invalid/v1",
                    "ATLAS_LLM_KEY_ENV": "ATLAS_TEST_LLM_KEY",
                    "ATLAS_TEST_LLM_KEY": "test-key",
                },
            )
        )
        self.enterContext(patch("openai.AsyncOpenAI", side_effect=self.mock_sdk))

    def client(self, config: Path) -> TestClient:
        with patch.dict(os.environ, {"ATLAS_CONFIG": str(config)}):
            return TestClient(application())

    def mock_sdk(self, **kwargs):
        return AsyncOpenAI(
            **kwargs,
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(self.complete)
            ),
        )

    def complete(self, request):
        self.assertEqual(
            str(request.url), "https://llm.example.invalid/v1/chat/completions"
        )
        self.assertEqual(request.headers["authorization"], "Bearer test-key")
        body = json.loads(request.content)
        self.completions.append(body)
        if "response_format" in body:
            content = json.dumps(
                {
                    "bundle": self.selected_bundle,
                    "query": body["messages"][-1]["content"],
                }
            )
        else:
            content = "LPBF diagnostics complete."
        return httpx.Response(
            200,
            json={
                "id": "test",
                "object": "chat.completion",
                "created": 1,
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": content},
                    }
                ],
            },
        )

    def evidence(self):
        message = self.completions[-1]["messages"][-1]["content"]
        header, payload = message.split("\n", 1)
        self.assertEqual(header, "Workflow tool results (JSON):")
        return json.loads(payload)

    def test_chat_metrics_and_persistence(self):
        config = isolated_config(self.directory)
        with self.client(config) as client:
            self.assertEqual(
                client.get("/api/v1/run").json()["active_agent"], "process_monitor"
            )
            spec = client.get("/api/v1/dashboard").json()
            self.assertEqual(spec["widgets"][0]["title"], "Measured laser power")
            metric = spec["widgets"][0]["metric"]
            self.assertEqual(
                client.get("/api/v1/metrics", params={"name": metric}).json(),
                [],
            )
            first = client.post(
                "/api/v1/invoke", json={"prompt": "Inspect the laser power"}
            )
            self.assertEqual(first.status_code, 200, first.text)
            conversation_id = first.json()["conversation_id"]
            other = client.post("/api/v1/invoke", json={"prompt": "Another reading"})
            self.assertNotEqual(other.json()["conversation_id"], conversation_id)
            points = client.get(
                "/api/v1/metrics",
                params={
                    "name": metric,
                    "conversation_id": conversation_id,
                },
            ).json()
            self.assertEqual([point["value"] for point in points], [94.815])
            self.assertEqual(
                client.get(
                    "/api/v1/metrics",
                    params={
                        "name": "unpublished",
                    },
                ).status_code,
                404,
            )
        with self.client(config) as client:
            messages = f"/api/v1/conversations/{conversation_id}/messages"
            self.assertEqual(
                [message["role"] for message in client.get(messages).json()],
                ["user", "assistant"],
            )
            self.assertEqual(
                client.delete(f"/api/v1/conversations/{conversation_id}").status_code,
                204,
            )
            self.assertEqual(client.get(messages).status_code, 404)

    def test_configure_model_and_provider_and_disable_analytics(self):
        path = isolated_config(self.directory, analytics={"enabled": False})
        base = yaml.safe_load(path.read_text())
        base["models"]["anomaly"]["settings"]["thresholds"]["laser_power"] = 1.0
        base["data_providers"]["replay"]["settings"]["dataset"] = str(
            ROOT / "examples/lpbf/fixtures/L0002.csv"
        )
        path.write_text(yaml.safe_dump(base))
        with self.client(path) as client:
            response = client.post("/api/v1/invoke", json={"prompt": "Check"})
            self.assertEqual(response.status_code, 200, response.text)
            result = self.evidence()["diagnose"]
            self.assertEqual(result["source"], "L0002.csv")
            self.assertEqual(result["diagnostics"]["status"], "anomaly")
            self.assertFalse(client.get("/api/v1/capabilities").json()["analytics"])
            self.assertEqual(
                client.get("/api/v1/metrics", params={"name": "lpbf.laser_power"}).json(),
                [],
            )

    def test_lpbf_profile_uses_original_csv_and_dashboard(self):
        config = isolated_config(self.directory)
        with self.client(config) as client:
            self.assertEqual(client.get("/api/v1/run").json()["agent_type"], "workflow")
            dashboard = client.get("/api/v1/dashboard").json()
            self.assertEqual(dashboard["title"], "LPBF process monitoring")
            response = client.post(
                "/api/v1/invoke", json={"prompt": "Inspect the laser power"}
            )
            self.assertEqual(response.status_code, 200, response.text)
            result = self.evidence()
            self.assertEqual(result["diagnose"]["source"], "L0001.csv")
            self.assertEqual(result["diagnose"]["sample"]["build_time_us"], 83800)
            self.assertEqual(
                result["diagnose"]["sample"]["laser_power"],
                {"command": 100.0, "measured": 94.815},
            )
            self.assertEqual(
                result["diagnose"]["diagnostics"]["status"], "partially_evaluated"
            )
            self.assertEqual(len(result["history"]), 10)
            points = client.get(
                "/api/v1/metrics", params={"name": "lpbf.laser_power"}
            ).json()
            self.assertEqual([point["value"] for point in points], [94.815])

    def test_metropt3_loading_alert_follows_replay_position(self):
        import pandas as pd

        training = pd.DataFrame(
            {key: range(50) for key in forest.FEATURES}
        )
        artifact = self.directory / "forest.joblib"
        forest.save_model(forest.train_model(training), artifact)
        config = isolated_config(self.directory, profile="air_compression")
        deployment = yaml.safe_load(config.read_text())
        deployment["models"]["anomaly"]["settings"]["isolation_forest_path"] = artifact.name
        config.write_text(yaml.safe_dump(deployment))
        route = "/api/v1/simulation/replay"
        with self.client(config) as client:
            for step, seconds, status in [
                (72, 604, "anomaly"), (71, 595, "normal"), (1, 0, "normal")
            ]:
                client.post(
                    f"{route}/start",
                    json={"start_sample": step, "steps_per_second": 0.1},
                ).raise_for_status()
                client.post(f"{route}/stop").raise_for_status()
                client.post(
                    "/api/v1/invoke", json={"prompt": "Is the compressor overloaded?"}
                ).raise_for_status()
                evidence = self.evidence()
                diagnosis = evidence["diagnose"]
                history = evidence["history"]
                self.assertEqual(len(history), min(step, 10))
                self.assertEqual(history[-1]["timestamp"], diagnosis["timestamp"])
                self.assertEqual(history[-1]["loaded_seconds"], seconds)
                if step == 72:
                    self.assertEqual(history[-2]["loaded_seconds"], 595)
                result = diagnosis["diagnostics"]
                forest_result = result["isolation_forest"]
                self.assertEqual(
                    forest_result["status"],
                    "anomaly" if forest_result["score"] < 0 else "normal",
                )
                self.assertEqual(result["loaded_seconds"], seconds)
                self.assertEqual(result["threshold_seconds"], 600)
                self.assertEqual(result["status"], status)
            for widget in client.get("/api/v1/dashboard").json()["widgets"]:
                name = widget["metric"]
                points = client.get("/api/v1/metrics", params={"name": name}).json()
                self.assertTrue(points, name)
                if name == "metropt3.anomaly":
                    self.assertCountEqual([p["value"] for p in points], [1, 0, 0])

    def test_running_replay_uses_one_snapshot_per_chat_request(self):
        config = isolated_config(self.directory, profile="air_compression")
        route = "/api/v1/simulation/replay"
        with self.client(config) as client:
            with patch("atlas.data.replay.monotonic", return_value=100):
                client.post(
                    f"{route}/start",
                    json={"start_sample": 71, "steps_per_second": 1},
                ).raise_for_status()
            with patch("atlas.data.replay.monotonic", side_effect=[100, 101]):
                for seconds, status in [(595, "normal"), (604, "anomaly")]:
                    client.post(
                        "/api/v1/invoke",
                        json={"prompt": "Is the compressor overloaded?"},
                    ).raise_for_status()
                    evidence = self.evidence()
                    diagnosis = evidence["diagnose"]
                    self.assertEqual(
                        evidence["history"][-1]["timestamp"], diagnosis["timestamp"]
                    )
                    self.assertEqual(evidence["history"][-1]["loaded_seconds"], seconds)
                    self.assertEqual(diagnosis["diagnostics"]["loaded_seconds"], seconds)
                    self.assertEqual(diagnosis["diagnostics"]["status"], status)

    def test_metropt3_missing_analog_readings_preserve_chat(self):
        dataset = self.directory / "missing_readings.csv"
        start = datetime(2020, 7, 15, 12)
        with dataset.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["timestamp", *SIGNALS, *DIGITAL])
            writer.writeheader()
            for index in range(7):
                row = dict.fromkeys([*SIGNALS, *DIGITAL], 0)
                row.update(
                    timestamp=(start + timedelta(seconds=index * 10)).isoformat(),
                    DV_eletric=1,
                    TP3="NaN" if index == 6 else 5,
                    H1="" if index == 6 else 1,
                    Motor_current="Inf" if index == 4 else 7,
                )
                writer.writerow(row)
        config = isolated_config(
            self.directory,
            profile="air_compression",
            data_providers={
                "replay": {
                    "type": "metropt3_csv",
                    "settings": {
                        "dataset": str(dataset),
                        "first_sample": 6,
                        "samples": 2,
                    },
                }
            },
        )
        with self.client(config) as client:
            client.post(
                "/api/v1/invoke", json={"prompt": "Is the compressor overloaded?"}
            ).raise_for_status()
            evidence = self.evidence()
            diagnosis = evidence["diagnose"]
            sample = diagnosis["sample"]
            self.assertEqual(diagnosis["diagnostics"]["loaded_seconds"], 60)
            self.assertEqual(diagnosis["diagnostics"]["status"], "normal")
            for field in ("TP3", "H1", "pressure_change_60s", "motor_current_mean_60s"):
                with self.subTest(field=field):
                    self.assertIsNone(sample[field])
                    self.assertIsNone(evidence["history"][-1][field])
            pressure = client.get("/api/v1/metrics", params={"name": "metropt3.TP3"})
            self.assertEqual(pressure.raise_for_status().json(), [])

    def test_cnc_replay_diagnostics_history_and_metrics(self):
        config = isolated_config(self.directory, profile="cnc_milling")
        route = "/api/v1/simulation/replay"
        with self.client(config) as client:
            for position, expected in [(1, "normal"), (2897, "anomaly")]:
                start = client.post(
                    f"{route}/start",
                    json={"start_sample": position, "steps_per_second": 0.1},
                )
                self.assertEqual(start.status_code, 200, start.text)
                client.post(f"{route}/stop").raise_for_status()
                response = client.post(
                    "/api/v1/invoke", json={"prompt": "Inspect spindle torque"}
                )
                self.assertEqual(response.status_code, 200, response.text)
                evidence = self.evidence()
                result = evidence["diagnose"]
                self.assertEqual(result["diagnostics"]["status"], expected)
                self.assertEqual(evidence["history"][-1]["timestamp"], result["timestamp"])

            self.assertEqual(len(evidence["history"]), 10)
            metrics = {m["name"]: m for m in result["diagnostics"]["metrics"]}
            self.assertEqual(metrics["spindle_torque"]["status"], "anomaly")
            self.assertEqual(metrics["spindle_torque"]["measured_value"], -58.78514)
            for widget in client.get("/api/v1/dashboard").json()["widgets"]:
                name = widget["metric"]
                if name.startswith("cnc."):
                    points = client.get("/api/v1/metrics", params={"name": name}).json()
                    self.assertIn(
                        result["sample"][name.removeprefix("cnc.")],
                        [point["value"] for point in points],
                    )

    def test_replay_controls_change_the_sample_used_by_diagnostics(self):
        config = isolated_config(self.directory)
        base = "/api/v1/simulation"
        with self.client(config) as client:
            with patch("atlas.data.replay.monotonic", return_value=100) as clock:
                status = client.get(base).json()
                self.assertIsNone(status["live_provider"])
                self.assertEqual(status["sources"]["replay"]["position"], 64)
                self.assertEqual(
                    client.post(
                        f"{base}/replay/start", json={"start_sample": 65}
                    ).status_code,
                    422,
                )
                started = client.post(f"{base}/replay/start", json={"start_sample": 2})
                self.assertEqual(started.json()["position"], 2)
                clock.return_value = 101
                stopped = client.post(f"{base}/replay/stop").json()
                self.assertFalse(stopped["running"])
                self.assertTrue(stopped["paused"])
                self.assertEqual(stopped["position"], 3)
                clock.return_value = 110
                response = client.post(
                    "/api/v1/invoke", json={"prompt": "Inspect the laser power"}
                )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(
                    self.evidence()["diagnose"]["sample"]["build_time_us"], 77700
                )
                continued = client.post(f"{base}/replay/resume").json()
                self.assertEqual(continued["run"], started.json()["run"])
                self.assertEqual(continued["position"], 3)
                self.assertTrue(continued["running"])
                clock.return_value = 111
                steps = client.get(
                    f"{base}/replay/steps", params={"run": continued["run"]}
                ).json()
                self.assertEqual([step["step"] for step in steps], [2, 3, 4])
                client.post(f"{base}/replay/start", json={"start_sample": 63})
                clock.return_value = 112
                end = client.get(base).json()["sources"]["replay"]
                self.assertEqual(end["position"], 64)
                self.assertFalse(end["running"])

    def test_replay_queues_csv_files_and_reports_each_step(self):
        dataset_dir = self.directory / "datasets"
        dataset_dir.mkdir()
        config = isolated_config(
            self.directory,
            data_providers={
                "replay": {
                    "type": "nist_csv",
                    "settings": {"dataset_directory": "datasets"},
                }
            },
        )
        route = "/api/v1/simulation/replay"
        fixture = (ROOT / "examples/lpbf/fixtures/L0001.csv").read_text().splitlines()
        scientific_timestamp = fixture[2].replace(",77700,", ",7.77e+04,", 1)
        (dataset_dir / "L10.csv").write_text(
            "\n".join([scientific_timestamp, fixture[3]])
        )
        with self.client(config) as client:
            (dataset_dir / "L2.csv").write_text("\n".join(fixture[:2]))
            (dataset_dir / "L11.csv").write_text("\n".join(fixture[4:]))
            with patch("atlas.data.replay.monotonic", return_value=100) as clock:
                started = client.post(
                    f"{route}/start",
                    json={
                        "start_sample": 1,
                        "steps_per_second": 2,
                    },
                )
                self.assertEqual(started.status_code, 200, started.text)
                self.assertEqual(
                    started.json()["sources"], ["L2.csv", "L10.csv", "L11.csv"]
                )
                self.assertEqual(started.json()["source"], "L2.csv")
                clock.return_value = 101
                status = client.get("/api/v1/simulation").json()["sources"]["replay"]
                self.assertEqual((status["position"], status["source"]), (3, "L10.csv"))
                response = client.post(
                    "/api/v1/invoke", json={"prompt": "Inspect the laser power"}
                )
                self.assertEqual(response.status_code, 200, response.text)
                evidence = self.evidence()
                self.assertEqual(evidence["diagnose"]["source"], "L10.csv")
                self.assertEqual(
                    [sample["source"] for sample in evidence["history"]],
                    ["L2.csv", "L2.csv", "L10.csv"],
                )
                clock.return_value = 132
                steps = client.get(
                    f"{route}/steps", params={"run": status["run"], "limit": 50}
                ).json()
                self.assertEqual(
                    [(step["step"], step["record"]["source_id"]) for step in steps[:5]],
                    [
                        (1, "L2.csv"),
                        (2, "L2.csv"),
                        (3, "L10.csv"),
                        (4, "L10.csv"),
                        (5, "L11.csv"),
                    ],
                )
                self.assertEqual(steps[2]["record"]["payload"]["build_time_us"], 77700)
                tail = client.get(
                    f"{route}/steps", params={"run": status["run"], "start": 51}
                ).json()
                self.assertEqual(
                    [step["step"] for step in steps + tail], list(range(1, 65))
                )

    def test_openai_compatible_sdk_routes_and_synthesizes(self):
        selected_config = self.directory / "deployment/lpbf.yaml"
        selected_config.parent.mkdir()
        isolated_config(self.directory).rename(selected_config)
        (self.directory / ".env").write_text("ATLAS_CONFIG=deployment/lpbf.yaml\n")
        os.environ.pop("ATLAS_CONFIG", None)
        with TestClient(application()) as client:
            self.assertEqual(
                client.get("/api/v1/run").json()["completion_provider"],
                "openai_compatible",
            )
            response = client.post(
                "/api/v1/invoke", json={"prompt": "Inspect the laser power"}
            )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["response"], "LPBF diagnostics complete.")
        routing, synthesis = self.completions
        self.assertEqual(routing["response_format"]["type"], "json_schema")
        self.assertEqual(synthesis["model"], "test-model")
        self.assertEqual(
            self.evidence()["diagnose"]["sample"]["laser_power"]["measured"], 94.815
        )

    def test_examples_can_route_to_history_without_diagnostics(self):
        self.selected_bundle = "historical_comparison"
        cases = [
            ("lpbf", "How did measured laser power change recently?", "laser_power"),
            ("air_compression", "How did panel pressure change recently?", "TP3"),
            ("cnc_milling", "Has the spindle torque changed recently?", "spindle_torque"),
        ]
        for profile, prompt, field in cases:
            with self.subTest(profile=profile):
                config = isolated_config(self.directory, profile=profile)
                self.completions.clear()
                with self.client(config) as client:
                    client.post("/api/v1/invoke", json={"prompt": prompt}).raise_for_status()
                routing, _ = self.completions
                schema = routing["response_format"]["json_schema"]["schema"]
                self.assertEqual(
                    schema["properties"]["bundle"]["enum"],
                    ["diagnostics", "historical_comparison"],
                )
                evidence = self.evidence()
                self.assertEqual(set(evidence), {"history"})
                history = evidence["history"]
                self.assertEqual(len(history), 10)
                self.assertIn(field, history[-1])
                if profile == "lpbf":
                    self.assertEqual(history[-1]["source"], "L0001.csv")
                    self.assertIn("build_time_us", history[-1])
                else:
                    self.assertIn("timestamp", history[-1])

    def test_application_requires_config_path(self):
        os.environ.pop("ATLAS_CONFIG", None)
        with self.assertRaisesRegex(ValueError, "Set ATLAS_CONFIG"):
            application()

    def test_select_test_only_agent_by_configuration(self):
        class Settings(BaseModel):
            reply: str

        class Dummy:
            def __init__(self, settings, resources):
                self.reply = settings.reply

            async def run(self, request, context):
                return AgentResponse(status="ok", answer=self.reply)

        class TestPlugin:
            def register(self, registries):
                registries.agents.register("dummy", Dummy, Settings)

        path = self.directory / "config.yaml"
        config = {
            "schema_version": 1,
            "plugins": ["test"],
            "agents": {
                "alternate": {
                    "type": "dummy",
                    "settings": {"reply": "Configured agent"},
                }
            },
            "active_agent": "alternate",
        }
        path.write_text(yaml.safe_dump(config))
        with TestClient(create_app(path, {"test": TestPlugin()})) as client:
            status = client.get("/api/v1/run").json()
            self.assertEqual(status["agent_type"], "dummy")
            self.assertIsNone(status["completion_provider"])
            self.assertEqual(
                client.post("/api/v1/invoke", json={"prompt": "Question"}).json()[
                    "response"
                ],
                "Configured agent",
            )
        config["agents"]["alternate"]["type"] = "missing"
        path.write_text(yaml.safe_dump(config))
        with self.assertRaisesRegex(ValueError, "Unknown component"):
            with TestClient(create_app(path, {"test": TestPlugin()})):
                self.fail("Startup should have failed")
