import os
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo
from test_api import TODAY

from kapustochka import main


@pytest.fixture(scope="module")
def database_url():
    admin_url = os.getenv("TEST_DATABASE_ADMIN_URL")
    if not admin_url:
        pytest.skip("Set TEST_DATABASE_ADMIN_URL to run the PostgreSQL integration tests.")
    name = f"kapustochka_test_{uuid4().hex}"
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield make_conninfo(admin_url, dbname=name)
        finally:
            conn.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@pytest.fixture()
def client(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setattr(main, "business_day", lambda: TODAY)
    with TestClient(main.app) as client:
        yield client


@pytest.fixture(autouse=True)
def isolated_demo_service(monkeypatch):
    monkeypatch.delenv("DEMO_MARKETPLACE_URL", raising=False)
    monkeypatch.delenv("DEMO_MARKETPLACE_TOKEN", raising=False)
