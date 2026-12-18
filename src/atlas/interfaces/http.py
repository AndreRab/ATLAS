"""Versioned ATLAS HTTP API."""

from collections.abc import Mapping
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from atlas.application.simulation import ReplayNotFound
from atlas.bootstrap.runtime import Atlas
from atlas.core.plugins import DomainPlugin
from atlas.interfaces.routes import conversations, monitoring, simulation


def create_app(
    path: Path,
    plugins: Mapping[str, DomainPlugin],
    origins: tuple[str, ...] = ("http://localhost:5173",),
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with Atlas.from_config(path, plugins) as runtime:
            app.state.runtime = runtime
            yield

    app = FastAPI(title="ATLAS", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(origins),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(ReplayNotFound)
    async def replay_not_found(request: Request, error: ReplayNotFound):
        return JSONResponse(
            {"detail": "Replay source is not configured"}, status_code=404
        )

    app.include_router(conversations.router, prefix="/api/v1")
    app.include_router(monitoring.router, prefix="/api/v1")
    app.include_router(simulation.router, prefix="/api/v1")
    return app
