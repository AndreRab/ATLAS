"""Versioned ATLAS HTTP API."""

from collections.abc import Mapping
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    StringConstraints,
)

from atlas.application.runtime import (
    Atlas,
    ConversationBusy,
    DomainPlugin,
    GenerationFailed,
    load_config,
)
from atlas.core.config import ComponentConfig, DashboardConfig
from atlas.data.providers import ReplayProvider


class StartReplay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sample: PositiveInt
    steps_per_second: float = Field(default=1, ge=0.1, le=60, allow_inf_nan=False)


class InvokeRequest(BaseModel):
    prompt: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]
    conversation_id: PositiveInt | None = None


class InvokeResponse(BaseModel):
    response: str
    conversation_id: int


class ConversationResponse(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    created_at: datetime


class Point(BaseModel):
    id: int
    timestamp: AwareDatetime
    value: float
    unit: str | None


class Capabilities(BaseModel):
    analytics: bool


def create_app(
    path: Path,
    plugins: Mapping[str, DomainPlugin],
    *,
    origins: tuple[str, ...] = ("http://localhost:5173",),
    llm_override: ComponentConfig | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = load_config(path)
        if llm_override and config.llm:
            config.llm = llm_override
        async with Atlas(config, path.parent, plugins) as runtime:
            app.state.runtime = runtime
            yield

    app = FastAPI(title="ATLAS", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(origins),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )
    chat = APIRouter()

    @chat.get("/conversations", response_model=list[ConversationResponse])
    async def conversations(request: Request):
        return request.app.state.runtime.chat.conversations()

    @chat.get(
        "/conversations/{conversation_id}/messages",
        response_model=list[MessageResponse],
    )
    async def messages(request: Request, conversation_id: PositiveInt):
        try:
            return request.app.state.runtime.chat.messages(conversation_id)
        except LookupError:
            raise HTTPException(404, "Conversation not found") from None

    @chat.delete("/conversations/{conversation_id}", status_code=204)
    async def delete(request: Request, conversation_id: PositiveInt):
        try:
            request.app.state.runtime.delete(conversation_id)
        except LookupError:
            raise HTTPException(404, "Conversation not found") from None
        except ConversationBusy:
            raise HTTPException(409, "Conversation is busy") from None
        return Response(status_code=204)

    @chat.post("/invoke", response_model=InvokeResponse)
    async def invoke(request: Request, body: InvokeRequest):
        try:
            return await request.app.state.runtime.invoke(
                body.prompt, body.conversation_id
            )
        except LookupError:
            raise HTTPException(404, "Conversation not found") from None
        except ConversationBusy:
            raise HTTPException(409, "Conversation is busy") from None
        except TimeoutError:
            raise HTTPException(504, "Response generation timed out") from None
        except GenerationFailed:
            raise HTTPException(502, "Response generation failed") from None

    app.include_router(chat, prefix="/api/v1")

    @app.get("/api/v1/capabilities")
    async def capabilities(request: Request) -> Capabilities:
        config = request.app.state.runtime.config
        return Capabilities(analytics=config.analytics.enabled)

    @app.get("/api/v1/dashboard")
    async def dashboard(request: Request) -> DashboardConfig:
        return request.app.state.runtime.config.dashboard

    @app.get("/api/v1/run")
    async def run_status(request: Request):
        config = request.app.state.runtime.config
        return {
            "status": "ready",
            "active_agent": config.active_agent,
            "agent_type": config.agents[config.active_agent].type,
            "completion_provider": config.llm.type if config.llm else None,
        }

    def replay_provider(request: Request, provider_id: str) -> ReplayProvider:
        provider = request.app.state.runtime.providers.get(provider_id)
        if not isinstance(provider, ReplayProvider):
            raise HTTPException(404, "Replay source is not configured")
        return provider

    @app.get("/api/v1/simulation")
    async def simulation(request: Request):
        runtime = request.app.state.runtime
        return {
            "live_provider": runtime.config.live_provider,
            "completion_provider": runtime.config.llm.type
            if runtime.config.llm
            else None,
            "sources": {
                key: provider.status()
                for key, provider in runtime.providers.items()
                if isinstance(provider, ReplayProvider)
            },
        }

    @app.post("/api/v1/simulation/{provider_id}/start")
    async def start_simulation(request: Request, provider_id: str, body: StartReplay):
        provider = replay_provider(request, provider_id)
        try:
            return await provider.start(body.start_sample, body.steps_per_second)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/api/v1/simulation/{provider_id}/steps")
    async def simulation_steps(
        request: Request,
        provider_id: str,
        run: str,
        start: PositiveInt = 1,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ):
        provider = replay_provider(request, provider_id)
        if run != provider.status()["run"]:
            raise HTTPException(409, "Replay has changed")
        return provider.steps(start, limit)

    @app.post("/api/v1/simulation/{provider_id}/stop")
    async def stop_simulation(request: Request, provider_id: str):
        return replay_provider(request, provider_id).stop()

    @app.post("/api/v1/simulation/{provider_id}/resume")
    async def resume_simulation(request: Request, provider_id: str):
        return replay_provider(request, provider_id).resume()

    @app.get("/api/v1/metrics", response_model=list[Point])
    async def metrics(
        request: Request,
        name: Annotated[str, Query(min_length=1, max_length=80)],
        conversation_id: PositiveInt | None = None,
        since: AwareDatetime | None = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
        before_id: PositiveInt | None = None,
    ):
        runtime = request.app.state.runtime
        if not runtime.analytics:
            return []
        allowed = {widget.metric for widget in runtime.config.dashboard.widgets}
        if name not in allowed:
            raise HTTPException(404, "Metric is not published")
        if conversation_id is not None:
            try:
                runtime.chat.require_conversation(conversation_id)
            except LookupError:
                raise HTTPException(404, "Conversation not found") from None
        return runtime.analytics.points(
            name,
            str(conversation_id) if conversation_id is not None else None,
            since,
            limit,
            before_id,
        )

    return app
