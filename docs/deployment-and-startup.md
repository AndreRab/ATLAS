# Deployment and startup

This walkthrough follows `make dev` from the environment file to an API
that can serve its first request. Use the [LPBF deployment](../examples/lpbf/config.yaml)
to follow the names and settings in the examples.

## From `make dev` to FastAPI

`make dev` runs `scripts/dev.py`, which starts Uvicorn and Vite. Uvicorn uses
`examples.serve:application` as its app factory. That function reads
`ATLAS_CONFIG` and passes the YAML path, the available example plugins, and the
frontend origin to `create_app()`. The deployment YAML selects which plugins
to register. The app factory attaches CORS middleware
and three groups of routes under `/api/v1` for conversations, monitoring,
and simulation. The `lifespan` function captures the path and plugin mapping
for startup. [Dev launcher](../scripts/dev.py) · [Server factory](../examples/serve.py) ·
[HTTP app](../src/atlas/interfaces/http.py)

```mermaid
sequenceDiagram
    participant S as serve.application
    participant F as FastAPI lifespan
    participant A as Atlas
    participant R as Registries
    S->>F: Provide the deployment path and available plugins
    F->>A: Atlas.from_config(path, plugins)
    A->>A: Load YAML and validate AtlasConfig
    A->>R: Register built-ins and enabled plugins
    A->>R: Validate configured component types and settings
    F->>A: Enter async with / call __aenter__()
    A->>R: Create components from factories
    A-->>F: Return the assembled runtime
    F->>F: Assign app.state.runtime and yield
```

## Resolve and validate the YAML

`ATLAS_CONFIG=examples/lpbf/config.yaml` is relative to the repository root.
Paths inside that file are resolved relative to its directory. For example,
`dataset_directory: fixtures` points to `examples/lpbf/fixtures/`, and
`database: ../../var/lpbf.sqlite3` points to `var/lpbf.sqlite3` in the repository.

The loader performs three operations in this order:

```python
raw = yaml.safe_load(stream)
resolved = resolve(raw)
config = AtlasConfig.model_validate(resolved)
```

1. **Parse.** PyYAML builds dictionaries, lists, and scalar values. For a key
   repeated within a mapping, PyYAML keeps the last value.
2. **Substitute.** `resolve()` walks the parsed values and replaces
   `${VARIABLE}` in strings with the value from the environment. For example,
   `${ATLAS_LLM_KEY_ENV}` can become `OPENAI_API_KEY`. The adapter reads the
   key itself from that variable when it is constructed.
3. **Validate the deployment.** Pydantic builds an `AtlasConfig`, including
   nested models such as `ComponentConfig` for providers. `AtlasConfig`
   checks links between named instances, including `active_agent`, bundle
   tool names, and tool dependencies.

For `data_providers.replay`, `config.data_providers["replay"].type` becomes
`"nist_csv"`, and `.settings` holds `{"dataset_directory": "fixtures"}`.
The provider schema is checked after type registration, when Atlas can look
up `ReplaySettings` for `nist_csv`. [YAML loader](../src/atlas/infrastructure/configuration.py) ·
[Configuration schema](../src/atlas/core/config.py) ·
[OpenAI-compatible adapter](../src/atlas/infrastructure/openai_compatible.py)

## Register types and build instances

`Registries` holds one registry for each kind of component: providers, models,
tools, agents, and LLM adapters. Each registry stores one entry per `type_id`
with a settings schema and a callable that constructs the component. A
`type_id` is unique within its registry. [Registry collection](../src/atlas/core/plugins.py) ·
[Registry implementation](../src/atlas/core/registry.py)

`build_registries()` adds built-in types first, including `workflow`,
`openai_compatible`, and `threshold`. It then resolves each name in `plugins`
in the YAML against the mapping from `serve.py` and calls the corresponding
plugin's `register()` method. The available mapping supplies Python objects.
The YAML chooses which of those objects are enabled for the deployment.
[Registry setup](../src/atlas/bootstrap/registration.py)

The LPBF provider registration is a concrete example:

```python
registries.providers.register("nist_csv", LPBFReplayProvider, ReplaySettings)
```

| Name | Role |
| --- | --- |
| `lpbf` | Key used to look up the plugin object supplied by `serve.py`. |
| `nist_csv` | Key used to look up the provider factory and its settings schema. |
| `replay` | Name of the provider instance created for this deployment. |
| `LPBFReplayProvider` | Python implementation called by the registry. |

`Atlas.__init__()` validates each configured component through its registry.
The workflow preflight also checks that the configured prompt files exist,
that its bundle names are defined, and that the deployment declares an LLM.
Then Python calls `Atlas.__aenter__()` when it reaches the `async with` in
the lifespan. That method calls `Registry.create()`, which parses settings
with the registered schema and invokes the factory with its dependencies.
[LPBF registration](../examples/lpbf/plugin.py) · [Runtime](../src/atlas/bootstrap/runtime.py)

The `diagnose` tool illustrates how dependencies become Python objects.
Atlas looks up its YAML dependencies `data_provider: replay` and
`model: anomaly`, puts those two objects in `ToolResources`, and passes
them to the registered tool factory. The factory uses them to construct
`Diagnostics`. The `history` tool receives the same `replay` provider.
[Tool resources](../src/atlas/core/plugins.py) · [Diagnostics tool](../examples/lpbf/tools/diagnostics.py)

## What goes into the running application

`__aenter__()` constructs all declared providers, models, and tools, creates
the configured LLM client if present, and constructs the one agent named by
`active_agent`. The agent receives its LLM, tools, bundles, and deployment
directory. The runtime opens SQLite for chat and, if enabled, analytics. It
then wires those dependencies into `runtime.conversations`,
`runtime.monitoring`, and `runtime.simulations`.

`__aenter__()` returns the `Atlas` instance itself. The lifespan saves that
instance in `app.state.runtime`, then reaches `yield` and lets the API serve
requests. Each route can obtain the same instance through `get_runtime()`.
The runtime closes resources in reverse construction order when FastAPI
shuts down or when construction fails partway through.
[Runtime lifecycle](../src/atlas/bootstrap/runtime.py) · [Route dependency](../src/atlas/interfaces/dependencies.py)

## Diagnose startup failures

| What you see | Where to check |
| --- | --- |
| `Set ATLAS_CONFIG to the path of a deployment YAML file.` | Set `ATLAS_CONFIG` in the shell or the repository's `.env`. |
| `Missing environment variable` | Check the `${...}` reference in YAML. If the error occurs during LLM client construction, check the variable named by `llm.settings.key_env`. |
| `references unknown data_provider` | Match the dependency value to a key under `data_providers`, such as `replay`. |
| `Plugin '…' is not enabled by the application` | Match the YAML plugin ID to a key in the mapping passed to `create_app()`. |
| `Unknown component type` | Check the YAML `type`, the type ID in `register()`, and the registry category used for that registration. |
| A settings validation error | Read the registered settings model for that type. For example, `ReplaySettings` requires exactly one source specification. |
| `Workflow prompt missing` | Resolve the configured prompt path from the deployment YAML directory. |

Once the runtime is ready, `GET /api/v1/run` reports its active agent,
agent type, and completion provider. The next walkthrough follows
[chat, replay, and metrics](chat-replay-and-metrics.md).
