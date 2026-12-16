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

## Своё Родное file source

| Variable | Local value or default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Existing PostgreSQL configuration | Marketplace tables are created at backend startup. |
| `APP_TIME_ZONE` | `Europe/Moscow` | Interprets file timestamps without offsets and groups marketplace sales by local completion date. |
| `TEST_DATABASE_ADMIN_URL` | Optional local PostgreSQL administrator DSN | Enables temporary-database tests for imports, sync recovery and tenant isolation. |

CSV and XLSX imports require no Своё Родное credentials or additional environment variables. Direct marketplace access and scheduled pulls require an approved read contract. See the [integration report and file format](svoe-rodnoe-integration.md).

## Demo marketplace service

| Variable | Local value or default | Purpose |
| --- | --- | --- |
| `DEMO_MARKETPLACE_URL` | `http://127.0.0.1:8020` | Internal API URL for the main backend. Set together with the service token to enable seeding on registration. |
| `DEMO_MARKETPLACE_TOKEN` | Generate with `openssl rand -hex 32` | Server-to-server bearer token, shared by the main backend and demo service. |
| `DEMO_MARKETPLACE_DB` | `/data/farmers.sqlite3` | SQLite path inside the demo container. The Compose volume persists it. |

See the [demo guide](demo-marketplace.md) for setup and usage.
