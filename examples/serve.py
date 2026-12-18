"""Start the ATLAS API using the deployment YAML selected by ATLAS_CONFIG."""

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

from atlas.interfaces.http import create_app
from examples.lpbf.plugin import LPBFPlugin

ROOT = Path(__file__).resolve().parents[1]


def application():
    load_dotenv(ROOT / ".env")
    configured = os.getenv("ATLAS_CONFIG")
    if not configured:
        raise ValueError("Set ATLAS_CONFIG to the path of a deployment YAML file.")
    origin = os.getenv("FRONTEND_URL", "http://localhost:5173")
    return create_app(ROOT / configured, {"lpbf": LPBFPlugin()}, origins=(origin,))


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(application(), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
