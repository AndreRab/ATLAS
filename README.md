# ATLAS

ATLAS is a modular framework for turning telemetry into operator-facing
analysis. Deployments configure data providers, domain models, tool bundles,
agents and dashboards. Plugins register domain implementations through
typed contracts.

## Quickstart

Install Python 3.13 or newer, uv, and Node.js 22.13+ or 24+. From this directory:

```bash
make setup
make dev
```

Open <http://localhost:5173>. The default LPBF profile reads sample rows from
NIST AMS 100-69 and uses an offline completion adapter. Ask **Inspect the laser
power**, then open the dashboard to see measured power, scan speed and tool
latency. Stop the development servers before switching profiles.

| Command | Agent implementation | Data and dashboard |
| --- | --- | --- |
| `make dev PROFILE=lpbf` | `workflow` | NIST CSV from the original demonstrator, LPBF telemetry |
| `make dev PROFILE=maintenance` | `workflow` | Synthetic bearing readings, vibration and latency |
| `make dev PROFILE=snapshot` | `snapshot` | Synthetic bearing snapshot, current reading and request count |

All profiles use the same backend entry point and frontend. The snapshot
agent is an example of a separate implementation selected from a plugin.
It runs a direct diagnostic and does not use a completion provider. The
framework registers `workflow` as its built-in agent.

Set `ATLAS_CONFIG` to select a custom deployment YAML instead of a named
profile. Configuration selects an instance through `active_agent` and an
implementation through that instance's `type`. Set `FRONTEND_URL` and
`BACKEND_URL` in the shell or the ignored root `.env` to change addresses.

The LPBF example ships the first 64 rows of the source CSV. Add compatible
AMS 100-69 CSV files to `examples/lpbf/fixtures/`. Each new replay scans the
directory and sorts filenames numerically so `L2.csv` comes before
`L10.csv`. In a custom profile, set `data_providers.replay.settings.dataset_directory`
to a different directory, `dataset` for one CSV, or `datasets` for an explicit
ordered list. Set `samples` only if you want to limit the number of records
per file.

Open **Dashboard → Simulation**, choose **Simulation**, and set the start
step and speed (0.1–60 steps per second). The files play in queue order,
with one row per step and automatic transition to the next file. The start
step is counted across the queue from 1. Expand a row in **Replay steps**
to see its values. The log grows throughout the run. Chat diagnoses the
current row on request. **Stop replay** holds that row, and **Continue**
resumes the same run at the same speed.

**Live connection** shows the deployment's configured live provider and hides
replay controls. To connect a product, register its provider plugin, configure
it under `data_providers`, wire the relevant tools to it, and identify it with
`live_provider` in the deployment YAML. The bundled deployments use local
fixtures. See the [migration status](MIGRATION_STATUS.md) for remaining work.

### Real LLM

The workflow demos default to an offline adapter. To use the OpenAI-compatible
adapter, set `ATLAS_LLM_MODEL` to a model available on your endpoint that
supports Chat Completions with JSON Schema response format. Set
`OPENAI_API_KEY` in your shell or ignored local `.env`. For another compatible
service set `ATLAS_LLM_BASE_URL` and optionally `ATLAS_LLM_KEY_ENV` to the
name of the environment variable holding its API key. Restart `make dev`.
Check that **Simulation** shows `openai_compatible` under **Completion provider**,
then send **Inspect the laser power** in chat. The workflow sends chat context
and selected diagnostic results to the configured endpoint.

## Architecture

| Package | Responsibility |
| --- | --- |
| `atlas.core` | Typed contracts, deployment configuration and component registries |
| `atlas.data` | Data providers and simulation lifecycle |
| `atlas.models` | Reference domain-model implementations |
| `atlas.reasoning` | Configured workflow, completion adapters and bounded tool execution |
| `atlas.application` | Plugin composition, request lifecycle and resource ownership |
| `atlas.infrastructure` | SQLite conversation storage and analytics |
| `atlas.interfaces` | Versioned HTTP API |

The HTTP API delegates to the application runtime. The runtime composes
components via registries. Domain code lives in plugins such as
[the bearing example](examples/predictive_maintenance/plugin.py). Its
[deployment YAML](examples/predictive_maintenance/config.yaml) selects a
provider, model, tools, bundles, agent instance and dashboard widgets.
Paths are resolved relative to the YAML file. Pass trusted plugins to
`create_app` or `Atlas.from_config`. Each factory registers a type ID and a
Pydantic settings model.

The server exposes `/api/v1` for chat, conversation history, run status,
dashboard configuration and metrics. The local example assumes one trusted
operator and one server worker. Outputs are intended for operator review.

## Verify

```bash
uv run --no-sync python -m unittest discover -s tests/unit
uv run --no-sync python -m unittest discover -s tests/integration
npm --prefix frontend run lint
npm --prefix frontend run build
```

Run `uv sync --locked` for the core and its development tools. Install the
`runtime` package extra to use the workflow and HTTP application.
