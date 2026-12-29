# ATLAS

ATLAS is a framework for building telemetry applications with chat, dashboards,
and data replay. A deployment YAML selects the providers, models, and tools
that the agent can use. The bundled LB-LPBF deployment replays laser powder
bed fusion measurements and answers questions about the current sample.

## Documentation

- [How ATLAS works](docs/how-atlas-works.md) introduces the LB-LPBF example and
  shows where to make common changes.
- [Deployment and startup](docs/deployment-and-startup.md) traces YAML loading,
  plugin registration, component construction, and FastAPI startup.
- [Chat, replay, and metrics](docs/chat-replay-and-metrics.md) follows requests
  through the running system and gives API examples to try locally.

## Quickstart

Install Python 3.13 or newer, uv, and Node.js 22.13+ or 24+.
Use the [environment template](.env.example) to configure your shell or the
ignored root `.env`. For the bundled example, set
`ATLAS_CONFIG=examples/lpbf/config.yaml`. Relative `ATLAS_CONFIG` paths start
at the repository root.

Set `ATLAS_LLM_MODEL` to a model that supports Chat Completions with JSON
Schema responses. Set `ATLAS_LLM_BASE_URL` to its endpoint and
`ATLAS_LLM_KEY_ENV` to the name of the variable that holds its API key.
For OpenAI, the template uses `https://api.openai.com/v1` and `OPENAI_API_KEY`.

Run these commands from the repository root.

```bash
make setup
make dev
```

Open <http://localhost:5173> and ask **Inspect the laser power**. The dashboard
shows measured power, scan speed, and tool latency after a diagnosis. To
advance through the NIST sample files, open **Dashboard → Simulation** and
start a replay. See [replay and data sources](docs/how-atlas-works.md#work-with-replay-data)
for the controls and dataset settings.

To run a different deployment, set `ATLAS_CONFIG` when starting `make dev`:

- **MetroPT-3 air compressor** — run `git lfs pull` to fetch the CSV, then run
  `ATLAS_CONFIG=examples/air_compression/config.yaml make dev`.
- **CNC milling** — run `ATLAS_CONFIG=examples/cnc_milling/config.yaml make dev`.

## Code map

| Where | What to look for |
| --- | --- |
| [LPBF example](examples/lpbf/) | Deployment YAML, plugin registration, CSV provider, anomaly model, tools, and prompts |
| [Core](src/atlas/core/) | Component contracts, configuration schemas, and registries |
| [Runtime assembly](src/atlas/bootstrap/) | Built-in types, plugin registration, and resource lifecycle |
| [Application services](src/atlas/application/) | Conversations, monitoring, and simulation |
| [HTTP API](src/atlas/interfaces/) | FastAPI startup and `/api/v1` routes |

The local example assumes one trusted operator and one server worker. The
workflow sends chat context and tool results to the configured LLM endpoint.

## Verify

```bash
uv run --no-sync python -m unittest discover -s tests/unit
uv run --no-sync python -m unittest discover -s tests/examples
uv run --no-sync python -m unittest discover -s tests/integration
npm --prefix frontend run lint
npm --prefix frontend run build
```

Run `uv sync --locked` for the core and its development tools, or add
`--no-dev` to install only the core. The `runtime` extra adds the workflow
and HTTP application. The `examples` extra adds pandas, joblib, and
scikit-learn for the notebooks and MetroPT-3 Isolation Forest.
`make setup` installs both extras and the dependencies for the full test suite.
