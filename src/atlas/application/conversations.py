"""Conversation use cases and request-scoped telemetry."""

import asyncio
from datetime import UTC, datetime, timedelta
from time import perf_counter
from typing import Protocol, TypedDict
from uuid import uuid4

from atlas.core.contracts import (
    AgentRequest,
    AnalyticsSink,
    BaseAgent,
    ChatMessage,
    ExecutionContext,
    Metric,
)


class ConversationLookup(Protocol):
    def require_conversation(self, conversation_id: int) -> None: ...


class ConversationStore(Protocol):
    def conversations(self) -> list[dict]: ...
    def messages(self, conversation_id: int) -> list[dict]: ...
    def append(self, conversation_id: int | None, prompt: str, answer: str) -> int: ...
    def delete(self, conversation_id: int) -> None: ...


class Invocation(TypedDict):
    response: str
    conversation_id: int


class ConversationBusy(Exception):
    pass


class GenerationFailed(Exception):
    pass


class RequestMetrics:
    def __init__(self) -> None:
        self.metrics: list[Metric] = []

    def emit_metric(self, metric: Metric, context: ExecutionContext) -> None:
        if len(self.metrics) < 512:
            self.metrics.append(metric)


class Conversations:
    def __init__(
        self,
        agent: BaseAgent,
        chat: ConversationStore,
        analytics: AnalyticsSink | None,
        agent_name: str,
        timeout: float,
    ) -> None:
        self.agent = agent
        self.chat = chat
        self.analytics = analytics
        self.agent_name = agent_name
        self.timeout = timeout
        self._busy: set[int] = set()

    def list_conversations(self) -> list[dict]:
        return self.chat.conversations()

    def messages(self, conversation_id: int) -> list[dict]:
        return self.chat.messages(conversation_id)

    def delete(self, conversation_id: int) -> None:
        if conversation_id in self._busy:
            raise ConversationBusy()
        self.chat.delete(conversation_id)

    async def invoke(self, prompt: str, conversation_id: int | None) -> Invocation:
        if conversation_id in self._busy:
            raise ConversationBusy()
        if conversation_id is not None:
            self._busy.add(conversation_id)
        try:
            return await self._invoke(prompt, conversation_id)
        finally:
            self._busy.discard(conversation_id)

    async def _invoke(self, prompt: str, conversation_id: int | None) -> Invocation:
        history = (
            self.chat.messages(conversation_id) if conversation_id is not None else []
        )
        request = AgentRequest(
            request_id=str(uuid4()),
            session_id=str(conversation_id or uuid4()),
            query=prompt,
            history=[
                ChatMessage(role=message["role"], content=message["content"])
                for message in history
            ],
        )
        context = ExecutionContext(
            request_id=request.request_id,
            session_id=request.session_id,
            deadline=datetime.now(UTC) + timedelta(seconds=self.timeout),
        )
        captured = RequestMetrics()
        if self.analytics is not None:
            context.use_analytics(captured)
        tags = {"agent": self.agent_name}
        started = perf_counter()
        context.metric("agent.started", 1, tags=tags)
        status = "error"
        try:
            try:
                async with asyncio.timeout(self.timeout):
                    response = await self.agent.run(request, context)
            except TimeoutError:
                raise
            except Exception:
                raise GenerationFailed() from None
            if response.status != "ok" or not response.answer.strip():
                raise GenerationFailed()
            conversation_id = self.chat.append(conversation_id, prompt, response.answer)
            status = "ok"
            return {"response": response.answer, "conversation_id": conversation_id}
        finally:
            context.metric("agent.executions", 1, tags=tags | {"status": status})
            context.metric(
                "agent.duration_ms",
                (perf_counter() - started) * 1000,
                "ms",
                tags | {"status": status},
            )
            if conversation_id is not None:
                context.session_id = str(conversation_id)
            if self.analytics is not None:
                for metric in captured.metrics:
                    try:
                        self.analytics.emit_metric(metric, context)
                    except Exception:
                        break
