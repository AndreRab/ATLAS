"""Start the shared ATLAS API with the repository's trusted example plugins."""

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

from atlas.core.config import ComponentConfig
from atlas.interfaces.http import create_app

ROOT = Path(__file__).resolve().parents[1]

PROFILES = {
    "lpbf": "examples/lpbf/config.yaml",
    "maintenance": "examples/predictive_maintenance/config.yaml",
    "snapshot": "examples/predictive_maintenance/snapshot.yaml",
}

def application(config: Path, origin: str = "http://localhost:5173"):
    from examples.fixture_llm import FixtureLLMPlugin
    from examples.lpbf.plugin import LPBFPlugin
    from examples.predictive_maintenance.plugin import MaintenancePlugin
    from examples.predictive_maintenance.snapshot import SnapshotPlugin

    plugins = {
        "lpbf": LPBFPlugin(),
        "maintenance": MaintenancePlugin(),
        "offline": FixtureLLMPlugin(),
        "snapshot_demo": SnapshotPlugin(),
    }
    model = os.getenv("ATLAS_LLM_MODEL")
    llm = None
    if model:
        llm = ComponentConfig(
            type="openai_compatible",
            settings={
                "model": model,
                "endpoint": os.getenv("ATLAS_LLM_BASE_URL", "https://api.openai.com/v1"),
                "key_env": os.getenv("ATLAS_LLM_KEY_ENV", "OPENAI_API_KEY"),
            },
        )
    return create_app(config, plugins, origins=(origin,), llm_override=llm)


def dev_application():
    load_dotenv(ROOT / ".env")
    profile = os.getenv("ATLAS_PROFILE", "lpbf")
    configured = os.getenv("ATLAS_CONFIG")
    if configured is None:
        if profile not in PROFILES:
            raise ValueError(
                f"Unknown ATLAS profile {profile!r}. Choose from {', '.join(PROFILES)}."
            )
        configured = PROFILES[profile]
    return application(
        ROOT / configured, os.getenv("FRONTEND_URL", "http://localhost:5173")
    )


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    uvicorn.run(
        application(args.config, os.getenv("FRONTEND_URL", "http://localhost:5173")),
        host="127.0.0.1",
        port=args.port,
    )


if __name__ == "__main__":
    main()
