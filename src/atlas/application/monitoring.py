"""Dashboard and run metadata queries."""

from datetime import datetime
from typing import Protocol

from atlas.application.conversations import ConversationLookup
from atlas.core.config import AtlasConfig, DashboardConfig


class MetricReader(Protocol):
    def points(
        self,
        name: str,
        session_id: str | None,
        since: datetime | None,
        limit: int,
        before_id: int | None,
    ) -> list[dict]: ...


class UnpublishedMetric(LookupError):
    pass


class Monitoring:
    def __init__(
        self,
        config: AtlasConfig,
        conversations: ConversationLookup,
        metrics: MetricReader | None,
    ) -> None:
        self.config = config
        self.conversations = conversations
        self.metrics = metrics
        self._published_metrics = {widget.metric for widget in config.dashboard.widgets}

    @property
    def analytics_enabled(self) -> bool:
        return self.config.analytics.enabled

    @property
    def dashboard(self) -> DashboardConfig:
        return self.config.dashboard

    def run_status(self) -> dict:
        return {
            "status": "ready",
            "active_agent": self.config.active_agent,
            "agent_type": self.config.agents[self.config.active_agent].type,
            "completion_provider": self.config.llm.type if self.config.llm else None,
        }

    def points(
        self,
        name: str,
        conversation_id: int | None,
        since: datetime | None,
        limit: int,
        before_id: int | None,
    ) -> list[dict]:
        if self.metrics is None:
            return []
        if name not in self._published_metrics:
            raise UnpublishedMetric(name)
        if conversation_id is not None:
            self.conversations.require_conversation(conversation_id)
        return self.metrics.points(
            name,
            str(conversation_id) if conversation_id is not None else None,
            since,
            limit,
            before_id,
        )
