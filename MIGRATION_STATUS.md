# ATLAS migration status

The previous cleanup removed the LPBF domain along with the old application.
ATLAS now carries a focused LPBF plugin and fixture. The original application
remains in its separate repository.

## Implementation and evidence

| Plan area | Current implementation and verification |
| --- | --- |
| Source audit | The source checkout was at `8187cf65a1c581bb9bcb4f01c0bf12930a33060c`. Audited the source CSV, simulation field order, anomaly logic and routing/synthesis prompts. |
| Tier 1 | The LPBF plugin reads the original headerless CSV and maps commanded/measured fields into ATLAS records. The regression fixture is the first 64 lines of `data/AMS_NIST/part01/L0001.csv` in the source checkout. The default profile loads a finite sample window. |
| Tier 2 | The LPBF model ports the source command-minus-measured deviation check and the original X/Y and laser-power thresholds. An unevaluated signal stays unevaluated. The independent maintenance example retains its own providers and models. |
| Tier 3 | The shared workflow keeps routing → tool bundle → synthesis. The LPBF profile uses prompts derived from the source and a deterministic completion adapter. The example-only snapshot type proves the same runtime can select another implementation with no completion provider. |
| Tier 4 | All three profiles share the HTTP routes and frontend. Titles, metric IDs, units and widget types come from the deployment YAML. Integration tests assert both agent types, distinct dashboard specifications and a measured LPBF value from the CSV. |
| Analytics | The LPBF diagnostics tool publishes measured power and speed. Shared execution metrics remain in the runtime and executor. |

Full LPBF migration remains partial. The current profile implements bounded
CSV loading, sequential multi-file replay with a configurable rate, and diagnostics. Fault-injection
modes, the complete routing catalogue, PDF retrieval and a fresh old-vs-new
benchmark remain open. The included sample and deterministic completion
adapter do not establish live sensor or LLM performance.
