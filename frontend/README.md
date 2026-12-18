# ATLAS frontend

The React/Vite app provides chat, conversation history and a configuration-driven
dashboard. Set `ATLAS_CONFIG` as described in the [root README](../README.md),
then run `make dev` from the repository root. The frontend reads the configured
backend origin and uses its `/api/v1` routes.

```bash
npm --prefix frontend run build
npm --prefix frontend run lint
```
