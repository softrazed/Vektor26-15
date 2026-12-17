# Architecture and integration plan

## Local application

- `src/frontend` contains React, TypeScript, Vite, and Tailwind. It serves the workspace and proxies `/api` to FastAPI.
- `src/backend` contains the Python 3.14 application, its uv lockfile, Ruff configuration, PostgreSQL schema, ranking rules, and tests.
- A farm account owns its records, chat history, sessions, and action journal. Passwords are salted and hashed with scrypt. The browser receives an HttpOnly session cookie, and PostgreSQL stores the hash of its token.
- Ranking is deterministic. A recommendation offers the signal, priority, effect, limits, and a preview. An explicit confirmation recomputes eligibility and writes the record change and journal entry in one transaction. Repeating the same successful confirmation returns the recorded outcome. Confirmed actions stay in their slots through the farm's current day.
- Canceling the preview closes the dialog. Dismissing an action stores optional feedback and excludes the same signal from subsequent selections until the farmer restores dismissed recommendations from the journal. Changed evidence can generate a different action.
- Chat sends the question, recent conversation history, and relevant recommendations to Patrick through RouterAI. Recommendation execution stays in the FastAPI confirmation endpoint. Chat history is stored after a successful exchange.

## Planned marketplace integration

| Stage | Plan |
| --- | --- |
| Read data | Map authenticated marketplace listings, inventory, sales, promotion dates, and aggregated customer segments to the current farm records. Preserve source IDs, import times, and coverage so the ranking engine can show uncertainty. |
| Preview | Show the farmer the proposed field change, its source signal, and the affected marketplace record. Validate record ownership and compare its version when the farmer confirms. Refresh the preview if it changed. |
| Test execution | Start with a sandbox write adapter. Journal the action ID, farmer confirmation, intended change, before and after values, timestamp, and result. Use the same ID across retries to prevent duplicate operations. |
| Pilot measurement | Compare the assistant's ranking with expert labels on supplied scenarios. Measure recommendation acceptance and time to the first useful action once pilot data exists. |
