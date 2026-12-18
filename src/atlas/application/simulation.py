"""Simulation use cases for providers that expose replay controls."""

from collections.abc import Mapping
from typing import Protocol, runtime_checkable

from atlas.core.contracts import BaseDataProvider


@runtime_checkable
class ReplayControls(Protocol):
    def status(self) -> dict: ...
    async def start(self, first: int, rate: float = 1) -> dict: ...
    def stop(self) -> dict: ...
    def resume(self) -> dict: ...
    def steps(self, start: int, limit: int) -> list[dict]: ...


class ReplayNotFound(LookupError):
    pass


class ReplayChanged(Exception):
    pass


class Simulations:
    def __init__(
        self,
        providers: Mapping[str, BaseDataProvider],
        live_provider: str | None,
        completion_provider: str | None,
    ) -> None:
        self._providers = {
            key: provider
            for key, provider in providers.items()
            if isinstance(provider, ReplayControls)
        }
        self._live_provider = live_provider
        self._completion_provider = completion_provider

    def status(self) -> dict:
        return {
            "live_provider": self._live_provider,
            "completion_provider": self._completion_provider,
            "sources": {
                key: provider.status() for key, provider in self._providers.items()
            },
        }

    def _provider(self, provider_id: str) -> ReplayControls:
        try:
            return self._providers[provider_id]
        except KeyError:
            raise ReplayNotFound(provider_id) from None

    async def start(self, provider_id: str, first: int, rate: float) -> dict:
        return await self._provider(provider_id).start(first, rate)

    def stop(self, provider_id: str) -> dict:
        return self._provider(provider_id).stop()

    def resume(self, provider_id: str) -> dict:
        return self._provider(provider_id).resume()

    def steps(self, provider_id: str, run: str, start: int, limit: int) -> list[dict]:
        provider = self._provider(provider_id)
        if run != provider.status()["run"]:
            raise ReplayChanged()
        return provider.steps(start, limit)
