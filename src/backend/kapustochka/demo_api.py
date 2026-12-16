import os
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import date
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel

from .demo_marketplace import DemoSnapshot, generate_snapshot


class Seed(BaseModel):
    registered_on: date


@contextmanager
def database(app: FastAPI) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(app.state.database_path)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    token = os.environ.get("DEMO_MARKETPLACE_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError("DEMO_MARKETPLACE_TOKEN must contain at least 32 characters")
    app.state.token = f"Bearer {token}".encode()
    app.state.database_path = Path(os.environ.get("DEMO_MARKETPLACE_DB", "/data/farmers.sqlite3"))
    with database(app) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS demo_farms (
                account_id TEXT PRIMARY KEY,
                registered_on TEXT NOT NULL,
                dataset TEXT NOT NULL CHECK (json_valid(dataset))
            )
        """)
    yield


app = FastAPI(
    title="Капусточка — синтетические данные",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


def authorize(request: Request, authorization: Annotated[str, Header()] = ""):
    if not secrets.compare_digest(request.app.state.token, authorization.encode()):
        raise HTTPException(
            401, "Требуется сервисный токен.", headers={"WWW-Authenticate": "Bearer"}
        )


@app.get("/health")
def health(request: Request):
    with database(request.app) as conn:
        conn.execute("SELECT 1 FROM demo_farms LIMIT 1").fetchone()
    return {"status": "ok"}


@app.put("/v1/farms/{account_id}", status_code=204, dependencies=[Depends(authorize)])
def seed_farm(account_id: UUID, seed: Seed, request: Request):
    with database(request.app) as conn:
        if conn.execute(
            "SELECT 1 FROM demo_farms WHERE account_id = ?", (str(account_id),)
        ).fetchone():
            return
        payload = generate_snapshot(account_id, seed.registered_on).model_dump_json()
        conn.execute(
            """
            INSERT INTO demo_farms (account_id, registered_on, dataset) VALUES (?, ?, ?)
            ON CONFLICT (account_id) DO NOTHING
        """,
            (str(account_id), seed.registered_on.isoformat(), payload),
        )


@app.get("/v1/farms/{account_id}", response_model=DemoSnapshot, dependencies=[Depends(authorize)])
def read_farm(account_id: UUID, request: Request):
    with database(request.app) as conn:
        row = conn.execute(
            "SELECT dataset FROM demo_farms WHERE account_id = ?", (str(account_id),)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Демо-ферма не найдена.")
    return Response(row[0], media_type="application/json", headers={"Cache-Control": "no-store"})
