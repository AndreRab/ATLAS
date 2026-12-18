"""Registration and construction of configured component types."""

from collections.abc import Callable, Mapping
from typing import Any

from pydantic import BaseModel, TypeAdapter

from atlas.core.config import ComponentId

_component_id = TypeAdapter(ComponentId)


class Registry[Component, Dependencies]:
    def __init__(self) -> None:
        self._factories: dict[
            str, Callable[[Mapping[str, Any], Dependencies], Component]
        ] = {}
        self._schemas: dict[str, type[BaseModel]] = {}

    def register[Settings: BaseModel](
        self,
        type_id: str,
        factory: Callable[[Settings, Dependencies], Component],
        settings_schema: type[Settings],
    ) -> None:
        _component_id.validate_python(type_id)
        if type_id in self._factories:
            raise ValueError(f"Component type already registered: {type_id!r}")

        def create(
            settings: Mapping[str, Any], dependencies: Dependencies
        ) -> Component:
            return factory(settings_schema.model_validate(settings), dependencies)

        self._factories[type_id] = create
        self._schemas[type_id] = settings_schema

    def validate(self, type_id: str, settings: Mapping[str, Any]) -> BaseModel:
        try:
            schema = self._schemas[type_id]
        except KeyError:
            raise ValueError(f"Unknown component type: {type_id!r}") from None
        return schema.model_validate(settings)

    def create(
        self, type_id: str, settings: Mapping[str, Any], dependencies: Dependencies
    ) -> Component:
        try:
            factory = self._factories[type_id]
        except KeyError:
            raise ValueError(f"Unknown component type: {type_id!r}") from None
        return factory(settings, dependencies)
