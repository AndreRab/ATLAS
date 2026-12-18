import json
import os
import unittest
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
from examples.serve import PROFILES, application

ROOT = Path(__file__).resolve().parents[2]


def isolated_config(
    destination: Path, profile: str = "maintenance", **overrides
) -> Path:
    source = ROOT / PROFILES[profile]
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


def evidence(response):
    return json.loads(
        response.json()["response"].split("```json\n", 1)[1].split("\n```", 1)[0]
    )


class APIIntegration(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def test_chat_metrics_and_persistence(self):
        config = isolated_config(self.directory)
        with TestClient(application(config)) as client:
            assert client.get("/api/v1/run").json()["active_agent"] == "monitor"
            spec = client.get("/api/v1/dashboard").json()
            self.assertEqual(spec["widgets"][0]["title"], "Bearing vibration")
            metric = spec["widgets"][0]["metric"]
            self.assertEqual(
                client.get("/api/v1/metrics", params={"name": metric}).json(),
                [],
            )
            first = client.post(
                "/api/v1/invoke", json={"prompt": "Inspect the reading"}
            )
            self.assertEqual(first.status_code, 200, first.text)
            self.assertTrue(evidence(first))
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
            self.assertEqual([point["value"] for point in points], [5.2])
            self.assertEqual(
                client.get(
                    "/api/v1/metrics",
                    params={
                        "name": "unpublished",
                    },
                ).status_code,
                404,
            )
        with TestClient(application(config)) as client:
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

    def test_substitute_model_and_provider_and_disable_analytics(self):
        path = isolated_config(
            self.directory,
            analytics={"enabled": False},
        )
        base = yaml.safe_load(path.read_text())
        for model, provider in (
            ("distance", "bearing_fixture"),
            ("threshold", "bearing_alternate"),
        ):
            with self.subTest(model=model, provider=provider):
                base["models"]["alert"]["type"] = model
                base["data_providers"]["bearing"]["type"] = provider
                if provider == "bearing_alternate":
                    base["data_providers"]["bearing"]["settings"] = {"reading": 5.2}
                path.write_text(yaml.safe_dump(base))
                with TestClient(application(path)) as client:
                    result = evidence(
                        client.post("/api/v1/invoke", json={"prompt": "Check"})
                    )["diagnose"]
                    self.assertEqual(result["model"], model)
                    self.assertEqual(
                        result["source"],
                        "alternate" if provider.endswith("alternate") else "fixture",
                    )
                    self.assertFalse(
                        client.get("/api/v1/capabilities").json()["analytics"]
                    )
                    self.assertEqual(
                        client.get(
                            "/api/v1/metrics",
                            params={
                                "name": "bearing.vibration",
                            },
                        ).json(),
                        [],
                    )

    def test_lpbf_profile_uses_original_csv_and_dashboard(self):
        config = isolated_config(self.directory, "lpbf")
        with TestClient(application(config)) as client:
            self.assertEqual(client.get("/api/v1/run").json()["agent_type"], "workflow")
            dashboard = client.get("/api/v1/dashboard").json()
            self.assertEqual(dashboard["title"], "LPBF process monitoring")
            response = client.post(
                "/api/v1/invoke", json={"prompt": "Inspect the laser power"}
            )
            self.assertEqual(response.status_code, 200, response.text)
            result = evidence(response)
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

    def test_replay_controls_change_the_sample_used_by_diagnostics(self):
        config = isolated_config(self.directory, "lpbf")
        base = "/api/v1/simulation"
        with TestClient(application(config)) as client:
            with patch("atlas.data.providers.monotonic", return_value=100) as clock:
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
                    evidence(response)["diagnose"]["sample"]["build_time_us"], 77700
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
            "lpbf",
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
        (dataset_dir / "L10.csv").write_text("\n".join([scientific_timestamp, fixture[3]]))
        with TestClient(application(config)) as client:
            (dataset_dir / "L2.csv").write_text("\n".join(fixture[:2]))
            (dataset_dir / "L11.csv").write_text("\n".join(fixture[4:]))
            with patch("atlas.data.providers.monotonic", return_value=100) as clock:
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
                self.assertEqual(evidence(response)["diagnose"]["source"], "L10.csv")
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
        config = isolated_config(self.directory, "lpbf")
        requests = []

        def complete(request):
            body = json.loads(request.content)
            requests.append(body)
            content = (
                '{"bundle":"diagnostics","query":"Inspect laser power"}'
                if "response_format" in body
                else "Measured laser power was 94.815 W."
            )
            return httpx.Response(
                200,
                json={
                    "id": "test",
                    "object": "chat.completion",
                    "created": 1,
                    "model": "test-model",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": content},
                        }
                    ],
                },
            )

        def sdk(**kwargs):
            return AsyncOpenAI(
                **kwargs,
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(complete)),
            )

        with patch.dict(
            os.environ, {"ATLAS_LLM_MODEL": "test-model", "OPENAI_API_KEY": "test-key"}
        ):
            with patch("openai.AsyncOpenAI", side_effect=sdk):
                with TestClient(application(config)) as client:
                    self.assertEqual(
                        client.get("/api/v1/run").json()["completion_provider"],
                        "openai_compatible",
                    )
                    response = client.post(
                        "/api/v1/invoke", json={"prompt": "Inspect the laser power"}
                    )
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(
                        response.json()["response"],
                        "Measured laser power was 94.815 W.",
                    )
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0]["response_format"]["type"], "json_schema")
        self.assertIn("94.815", requests[1]["messages"][-1]["content"])

    def test_snapshot_profile_selects_distinct_agent_without_llm(self):
        config = isolated_config(self.directory, "snapshot")
        with TestClient(application(config)) as client:
            status = client.get("/api/v1/run").json()
            self.assertEqual(status["agent_type"], "snapshot")
            self.assertEqual(status["active_agent"], "bearing_snapshot")
            response = client.post("/api/v1/invoke", json={"prompt": "Current reading"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(
                response.json()["response"],
                "Bearing snapshot: 2.8 mm/s, within threshold.",
            )
            dashboard = client.get("/api/v1/dashboard").json()
            self.assertEqual(dashboard["title"], "Bearing snapshot")
            self.assertEqual(dashboard["widgets"][0]["type"], "table")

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
