"""Registration and construction of configured component types."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, TypeAdapter

from atlas.core.config import ComponentId

_component_id = TypeAdapter(ComponentId)


@dataclass(frozen=True)
class _Registration[Component, Dependencies]:
    schema: type[BaseModel]
    create: Callable[[Mapping[str, Any], Dependencies], Component]


class Registry[Component, Dependencies]:
    def __init__(self) -> None:
        self._entries: dict[str, _Registration[Component, Dependencies]] = {}

    def register[Settings: BaseModel](
        self,
        type_id: str,
        factory: Callable[[Settings, Dependencies], Component],
        settings_schema: type[Settings],
    ) -> None:
        _component_id.validate_python(type_id)
        if type_id in self._entries:
            raise ValueError(f"Component type already registered: {type_id!r}")

        def create(
            settings: Mapping[str, Any], dependencies: Dependencies
        ) -> Component:
            return factory(settings_schema.model_validate(settings), dependencies)

        self._entries[type_id] = _Registration(schema=settings_schema, create=create)

    def _entry(self, type_id: str) -> _Registration[Component, Dependencies]:
        try:
            return self._entries[type_id]
        except KeyError:
            raise ValueError(f"Unknown component type: {type_id!r}") from None

    def validate(self, type_id: str, settings: Mapping[str, Any]) -> BaseModel:
        return self._entry(type_id).schema.model_validate(settings)

    def create(
        self, type_id: str, settings: Mapping[str, Any], dependencies: Dependencies
    ) -> Component:
        return self._entry(type_id).create(settings, dependencies)
