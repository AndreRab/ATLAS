# ATLAS frontend

The React/Vite app provides chat, conversation history and a configuration-driven
dashboard. Run `make dev` from the repository root. The frontend reads the
configured backend origin and uses its `/api/v1` routes.

```bash
npm --prefix frontend run build
npm --prefix frontend run lint
```
