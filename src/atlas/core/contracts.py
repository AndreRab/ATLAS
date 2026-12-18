"""Shared request, result and extension contracts."""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Literal, Protocol

from pydantic import AwareDatetime, BaseModel, Field, JsonValue, PrivateAttr

Status = Literal["ok", "error"]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AgentRequest(BaseModel):
    request_id: str
    session_id: str
    query: str = Field(min_length=1)
    history: list[ChatMessage] = Field(default_factory=list)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)


class ToolResult(BaseModel):
    status: Status
    payload: JsonValue = None
    evidence: list[JsonValue] = Field(default_factory=list)
    error: str | None = None


class AgentResponse(BaseModel):
    status: Status
    answer: str = ""
    evidence: list[JsonValue] = Field(default_factory=list)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)
    error: str | None = None


class DataSchema(BaseModel):
    schema_id: str
    fields: dict[str, str]
    units: dict[str, str] = Field(default_factory=dict)


class DataRecord(BaseModel):
    source_id: str
    timestamp: AwareDatetime
    schema_id: str
    payload: dict[str, JsonValue]


class ModelResult(ToolResult):
    model_id: str
    version: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)


class Metric(BaseModel):
    name: str
    value: float = Field(allow_inf_nan=False)
    timestamp: AwareDatetime
    unit: str | None = None
    tags: dict[str, str] = Field(default_factory=dict)


class AnalyticsSink(Protocol):
    def emit_metric(self, metric: Metric, context: "ExecutionContext") -> None: ...


class ExecutionContext(BaseModel):
    request_id: str
    session_id: str
    deadline: AwareDatetime | None = None
    _analytics: AnalyticsSink | None = PrivateAttr(default=None)

    def use_analytics(self, sink: AnalyticsSink | None) -> None:
        self._analytics = sink

    def metric(
        self,
        name: str,
        value: float,
        unit: str | None = None,
        tags: dict[str, str] | None = None,
    ) -> None:
        if self._analytics is not None:
            try:
                self._analytics.emit_metric(
                    Metric(
                        name=name,
                        value=value,
                        timestamp=datetime.now(UTC),
                        unit=unit,
                        tags=tags or {},
                    ),
                    self,
                )
            except Exception:
                # Telemetry must not affect the response path.
                return


class BaseAgent(Protocol):
    async def run(
        self, request: AgentRequest, context: ExecutionContext
    ) -> AgentResponse: ...


class BaseTool(Protocol):
    async def execute(
        self, context: ExecutionContext, arguments: Mapping[str, JsonValue]
    ) -> ToolResult: ...


class BaseDataProvider(Protocol):
    async def get_current_state(self) -> DataRecord: ...

    async def get_history(self, limit: int) -> list[DataRecord]: ...

    def get_schema(self) -> DataSchema: ...


class BaseDomainModel(Protocol):
    async def predict(self, data: DataRecord) -> ModelResult: ...
