# Local configuration

The FastAPI process reads the root `.env`. Values already present in the process environment take precedence.

| Variable | Local value or default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql://kapustochka:kapustochka-local@127.0.0.1:55432/kapustochka` | Connects to the local Compose service. |
| `APP_TIME_ZONE` | `Europe/Moscow` | Determines when Today rolls over and which dates count in the sales windows. |
| `COOKIE_SECURE` | `0` | Use `1` when serving the API over HTTPS. |
| `LLM_BASE_URL` | Example value `https://routerai.ru/api/v1` | Server-side base URL for the chat-completions API. |
| `LLM_MODEL` | Example value `openai/gpt-6-luna` | Model ID sent to the provider. |
| `LLM_API_KEY` | Set in your local `.env` | Server-side credential for chat. |

The Vite dev and preview servers forward `/api` to FastAPI on loopback port 8015. The frontend and browser receive no provider credential. PostgreSQL uses the named Compose volume `farm-data`, so records persist when services restart.
