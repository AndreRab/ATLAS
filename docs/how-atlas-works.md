# How ATLAS works

ATLAS runs a telemetry application from a deployment YAML. The bundled
laser powder bed fusion example (LB-LPBF) replays NIST CSV measurements,
compares measured signals with their commanded values, and uses an LLM
to explain the results in chat. Start with the
[LPBF deployment YAML](../examples/lpbf/config.yaml).

## Read the deployment

```yaml
plugins: [lpbf]
data_providers:
  replay:
    type: nist_csv
    settings: {dataset_directory: fixtures}
tools:
  diagnose:
    type: lpbf_diagnostics
    dependencies: {data_provider: replay, model: anomaly}
```

| In the YAML | How ATLAS uses it |
| --- | --- |
| `lpbf` | Enables the `LPBFPlugin` instance made available by `serve.py`. |
| `nist_csv`, `lpbf_diagnostics` | Select registered types in the provider and tool registries. |
| `replay`, `anomaly`, `diagnose` | Name configured instances. Dependencies and bundles refer to these names. |
| `settings` | Supplies values for a particular instance, such as the directory of CSV files. |

The [LPBF plugin](../examples/lpbf/plugin.py) registers a provider, an anomaly
model, and two tools. Each registration stores a factory and a Pydantic
settings schema under one type ID. The [registry](../src/atlas/core/registry.py)
uses the schema to check settings and the factory to build an instance. A
deployment can configure two instances of the same type with different names
and settings. ATLAS also registers shared types such as `workflow` and
`openai_compatible`. [Built-in registration](../src/atlas/bootstrap/registration.py)

## From startup to `app.state.runtime`

1. [`serve.py`](../examples/serve.py) loads the root `.env` and calls
   `create_app()` with the path from `ATLAS_CONFIG` and the available plugins.
   A relative `ATLAS_CONFIG` path starts at the repository root. Deployment
   paths such as `fixtures` and `prompts/routing.txt` start at the YAML file's
   directory.
2. FastAPI runs [`lifespan`](../src/atlas/interfaces/http.py) on startup.
   `Atlas.from_config()` reads the YAML into Python values, substitutes
   `${VARIABLE}` references from the environment, and validates the result
   with `AtlasConfig`. This catches references such as a tool pointing to a
   provider name missing from the YAML.
   [YAML loader](../src/atlas/infrastructure/configuration.py) ·
   [Configuration schema](../src/atlas/core/config.py)
3. During `Atlas.__init__()`, `build_registries()` calls `register()` on the
   plugins listed in the YAML. Atlas then checks the component types and
   validates their settings against the registered schemas.
   [Runtime initialization](../src/atlas/bootstrap/runtime.py)
4. Entering `async with` calls `Atlas.__aenter__()`. Atlas creates the configured
   providers, models, and tools, passes `replay` and `anomaly` into `diagnose`,
   creates the agent selected by `active_agent`, and wires the application
   services to their dependencies. The lifespan saves the resulting instance
   in `app.state.runtime`. At shutdown, `Atlas.__aexit__()` closes the resources
   owned by the runtime. [Runtime construction](../src/atlas/bootstrap/runtime.py)

## Follow a chat request

```mermaid
flowchart LR
    HTTP["POST /api/v1/invoke"] --> Chat["runtime.conversations"]
    Chat --> Agent["process_monitor workflow"]
    Agent --> Tools["Selected tool bundle"]
    Tools --> Answer["LLM synthesizes the answer"]
```

The [HTTP route](../src/atlas/interfaces/routes/conversations.py) gets the
running `Atlas` through a [FastAPI dependency](../src/atlas/interfaces/dependencies.py).
The conversation service loads chat history and calls the agent. The
[workflow](../src/atlas/reasoning/workflow.py) first asks the LLM to choose an
allowed bundle. In LPBF, `diagnostics` runs `diagnose` and `history` for
questions about current measurements and thresholds. `historical_comparison`
runs `history` for comparisons across recent readings. The workflow sends
chat context and tool results to the configured LLM endpoint to synthesize
an answer. The [conversation service](../src/atlas/application/conversations.py)
stores the exchange in SQLite.

The [diagnostics tool](../examples/lpbf/tools/diagnostics.py) also emits power
and speed measurements. Analytics records them when enabled. The dashboard
uses the YAML widget definitions to select which metrics to display.

## Work with replay data

In **Dashboard → Simulation**, choose **Simulation** and set the start step
and speed (0.1–60 steps per second). Replay advances one CSV row per step.
Step numbers count across the file queue. **Stop replay** holds the current
row and **Continue** resumes the same run. Expand a row in **Replay steps** to
inspect its values. Chat diagnostics reads the same provider instance, so it
sees the current row even while replay is paused.

Place compatible AMS 100-69 CSV files in [fixtures/](../examples/lpbf/fixtures/).
Each new replay scans the directory and sorts filenames numerically, so
`L2.csv` comes before `L10.csv`. To choose sources in YAML, set
`dataset_directory` for a directory, `dataset` for one file, or `datasets`
for an explicit ordered list. Set `samples` to limit the number of records
loaded per file.

For a live integration, register the live provider, add it under
`data_providers`, point the relevant tools to it, and set `live_provider` to
its instance name. The **Live connection** view displays the configured
provider. [Simulation service](../src/atlas/application/simulation.py)

## Find the right file to change

| Change | Entry point |
| --- | --- |
| Select a dataset, tune thresholds, or change a dashboard widget | [LPBF YAML](../examples/lpbf/config.yaml) |
| Read another CSV field or change how files are queued | [Data provider](../examples/lpbf/data_provider/) |
| Change how a signal is evaluated | [Anomaly model](../examples/lpbf/models/anomaly.py) |
| Change the tools' evidence or add another tool | [Tools](../examples/lpbf/tools/) and [plugin registration](../examples/lpbf/plugin.py) |
| Change the model's routing or synthesis instructions | [Prompts](../examples/lpbf/prompts/) |

For a new component type, implement it in the domain plugin, register its
factory and settings schema, then add a named instance with that type to the
deployment YAML. The shared runtime and HTTP routes use the same registries
and services for each deployment.

## Detailed walkthroughs

- [Deployment and startup](deployment-and-startup.md) follows the app factory,
  YAML validation, registry lookups, and FastAPI lifespan through startup.
- [Chat, replay, and metrics](chat-replay-and-metrics.md) traces what a request
  reads, what it writes, and how to inspect the results through the API.
