from collections.abc import Mapping
from pathlib import Path

from atlas.core.config import AtlasConfig
from atlas.core.plugins import DomainPlugin, Registries
from atlas.infrastructure.openai_compatible import OpenAICompatible, OpenAISettings
from atlas.models.threshold import ThresholdModel, ThresholdSettings
from atlas.reasoning.workflow import WorkflowAgent, WorkflowSettings


def build_registries(
    config: AtlasConfig, plugins: Mapping[str, DomainPlugin]
) -> Registries:
    registries = Registries()
    registries.agents.register("workflow", WorkflowAgent, WorkflowSettings)
    registries.llms.register(
        "openai_compatible",
        lambda settings, _: OpenAICompatible(settings),
        OpenAISettings,
    )
    registries.models.register(
        "threshold", lambda settings, _: ThresholdModel(settings), ThresholdSettings
    )
    for key in config.plugins:
        if key not in plugins:
            raise ValueError(f"Plugin {key!r} is not enabled by the application")
        plugins[key].register(registries)
    return registries


def validate_workflow(
    settings: WorkflowSettings, config: AtlasConfig, directory: Path
) -> None:
    missing = set(settings.bundles) - config.bundles.keys()
    if missing or not config.llm:
        raise ValueError(
            f"Workflow requires an LLM and known bundles. Missing: {sorted(missing)}"
        )
    for prompt in (settings.prompts.routing, settings.prompts.synthesis):
        if not (directory / prompt).is_file():
            raise ValueError(f"Workflow prompt missing: {prompt}")
