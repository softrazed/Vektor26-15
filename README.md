# Капусточка

Капусточка is a Russian-language farmer workspace. It keeps farm records in PostgreSQL and uses them to recommend up to three actions for today. Each recommendation shows the signal, why it is ranked where it is, the expected effect, and any limits in the data. A farmer can preview an action, confirm it, or ask Luna to explain it.

## Run locally

Prerequisites are Docker with Compose, Python 3.14 with uv, and Node.js 22.12 or newer.

Start PostgreSQL from the repository root.

```sh
docker compose up -d --wait db
```

Start the backend in one terminal.

```sh
cd src/backend
uv sync --locked
uv run uvicorn kapustochka.main:app --host 127.0.0.1 --port 8015
```

Start the frontend from the repository root in another terminal.

```sh
cd src/frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open [the local workspace](http://127.0.0.1:5173/). Register with an email and a password of at least ten characters. Check **Загрузить пример фермы с синтетическими данными** to populate the demo workspace. Leave it unchecked to start with an empty farm. To see dismissed cards again, select **Вернуть отклонённые рекомендации** in **Журнал**.

For chat, the backend reads `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` from the root `.env`. Keep your existing `.env` if you already have one. Otherwise, use [.env.example](.env.example) as a template. The sample configuration uses Luna via RouterAI. Farm management and recommendations run independently of chat.

## Demo API for the case presentation

Run `docker compose up -d --wait --build db demo-marketplace` after setting a demo token in `.env`. Register a new account with the synthetic-data checkbox, then open **Источники данных → Демо API** to see the HTTP import and **Сегодня** to see its recommendations. See the [demonstration guide](docs/demo-marketplace.md) for the full setup and presentation wording.

## Verify

```sh
cd src/backend
uv run ruff check
uv run ruff format --check
TEST_DATABASE_ADMIN_URL=postgresql://kapustochka:kapustochka-local@127.0.0.1:55432/postgres uv run pytest -q
```

The integration tests create and clean up their own database. Without `TEST_DATABASE_ADMIN_URL`, pytest runs the ranking tests and skips the PostgreSQL tests.

```sh
cd src/frontend
npm test
npm run build
```

- [Signals, ranking, and case results](docs/case-validation.md)
- [Architecture and marketplace integration plan](docs/architecture.md)
- [Configuration](docs/configuration.md)

## Своё Родное data source

Open **Источники данных** to enable CSV/XLSX imports for products and orders. Download a template from the import form. The app stores the authorized files’ normalized business data in PostgreSQL and makes the sales metrics available to the chat assistant. See the [integration report](docs/svoe-rodnoe-integration.md) for the file format and the API access the bank needs to confirm.
