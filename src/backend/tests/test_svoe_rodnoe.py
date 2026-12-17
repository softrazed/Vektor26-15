import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from zoneinfo import ZoneInfo

import httpx
import pytest
from openpyxl import Workbook
from psycopg import errors
from test_api import PASSWORD, register

from kapustochka import main
from kapustochka.integrations.svoe_rodnoe import storage
from kapustochka.integrations.svoe_rodnoe.files import load_records
from kapustochka.integrations.svoe_rodnoe.provider import (
    Batch,
    IntegrationError,
    Page,
    Product,
    ReadClient,
)

PREFIX = "/api/integrations/svoe-rodnoe"
TZ = ZoneInfo("Europe/Moscow")
PRODUCTS = "external_id,name,category,price,stock,updated_at,customer_phone\n0001,Мёд,Мёд,320,0,2026-12-01T10:00:00+03:00,secret\n"
ORDER_HEADER = "external_id,created_at,updated_at,completed_at,status,payment_status,total,refund_amount,line_id,product_id,quantity,unit_price,line_total\n"
FIRST = "s1,2026-12-01T10:00:00+03:00,2026-12-05T00:00:00Z,2026-12-04T20:00:00Z,completed,paid,600,,01,0001,2,300,600\n"
PENDING = (
    "s2,2026-12-02T10:00:00+03:00,2026-12-03T00:00:00Z,,pending,paid,350,,001,missing,1,350,350\n"
)
CANCELLED = (
    "s3,2026-12-02T10:00:00+03:00,2026-12-04T00:00:00Z,,cancelled,unpaid,300,,01,0001,1,300,300\n"
)
UNKNOWN_PAYMENT = (
    "s4,2026-12-02T10:00:00+03:00,2026-12-04T00:00:00Z,,completed,unknown,999,,01,0001,1,999,999\n"
)


def xlsx(*rows):
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    contents = BytesIO()
    workbook.save(contents)
    workbook.close()
    return contents.getvalue()


def upload(client, domain, body, format="csv"):
    return client.post(
        f"{PREFIX}/imports/{domain}/{format}",
        content=body.encode() if isinstance(body, str) else body,
        headers={"Content-Type": "application/octet-stream"},
    )


def enable(client):
    assert client.post(f"{PREFIX}/file-source").status_code == 204


def test_file_normalization_and_pii_minimization():
    product = load_records(PRODUCTS.encode(), "csv", "products", TZ).records[0]
    assert product.external_id == "0001"
    assert product.stock == 0
    assert product.price == Decimal("320")
    assert product.updated_at == datetime(2026, 12, 1, 7, tzinfo=UTC)
    assert "secret" not in product.model_dump_json()
    orders = load_records((ORDER_HEADER + FIRST + FIRST).encode(), "csv", "orders", TZ).records
    assert len(orders) == len(orders[0].items) == 1
    assert orders[0].items[0].external_id == "01"


def test_xlsx_and_spreadsheet_validation():
    header = ["external_id", "name", "created_at", "price"]
    row = ["0001", "Мёд", datetime(2026, 12, 1, 10), 1.99]
    product = load_records(xlsx(header, row), "xlsx", "products", TZ).records[0]
    assert product.external_id == "0001"
    assert product.price == Decimal("1.99")
    assert product.created_at == datetime(2026, 12, 1, 7, tzinfo=UTC)
    with pytest.raises(IntegrationError, match="Замените формулы"):
        load_records(xlsx(header, [*row[:3], "=1+1"]), "xlsx", "products", TZ)
    with pytest.raises(IntegrationError, match="Проверьте поле external_id"):
        load_records(xlsx(header, [1, *row[1:]]), "xlsx", "products", TZ)
    with pytest.raises(IntegrationError, match="Не удалось прочитать файл"):
        load_records(b"bad xlsx", "xlsx", "products", TZ)
    with pytest.raises(IntegrationError, match="Поля заказа должны совпадать"):
        load_records(
            (ORDER_HEADER + FIRST + FIRST.replace("600,,01", "601,,02")).encode(),
            "csv",
            "orders",
            TZ,
        )


def test_read_http_auth_pagination_and_retry(monkeypatch):
    requests = []
    delays = []

    async def sleep(value):
        delays.append(value)

    def reply(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Basic dGVzdDpzZWNyZXQ="
        assert request.url.params["updated_since"] == "checkpoint-a"
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        if len(requests) == 2:
            return httpx.Response(503)
        if "page" not in request.url.params:
            return httpx.Response(200, json={"records": [1], "next": "b"})
        assert request.url.params["page"] == "b"
        return httpx.Response(200, json={"records": [2], "checkpoint": "checkpoint-b"})

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            reader = ReadClient(
                client, "https://marketplace.example/api", httpx.BasicAuth("test", "secret")
            )
            result = await reader.paginate(
                "/orders",
                lambda c: {"updated_since": "checkpoint-a"} | ({"page": c} if c else {}),
                lambda body: Page(body["records"], body.get("next"), body.get("checkpoint")),
            )
            assert result == Batch([1, 2], "checkpoint-b")
            with pytest.raises(ValueError):
                await reader.get_json("//other.example/path")

    monkeypatch.setattr("kapustochka.integrations.svoe_rodnoe.provider.asyncio.sleep", sleep)
    asyncio.run(check())
    assert delays == [2, 2]


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        (httpx.Response(401, text="test-private-response"), "authorization_required"),
        (httpx.Response(403), "authorization_required"),
        (httpx.Response(302, headers={"location": "https://other.example/"}), "upstream_rejected"),
        (httpx.Response(429, headers={"Retry-After": "61"}), "rate_limited"),
        (httpx.Response(200, content=b"not-json"), "invalid_response"),
        (httpx.Response(200, json={"items": [], "next": "loop"}), "incomplete_pagination"),
    ],
)
def test_read_http_sanitized_errors_and_cursor_guard(reply, code):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        return reply

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handle), follow_redirects=True
        ) as client:
            reader = ReadClient(client, "https://marketplace.example")
            with pytest.raises(IntegrationError) as failure:
                await reader.paginate(
                    "/orders",
                    lambda cursor: {"next": cursor},
                    lambda body: Page(body["items"], body["next"]),
                )
            assert failure.value.code == code
            assert "test-private-response" not in str(failure.value)

    asyncio.run(check())
    assert calls == ["marketplace.example"] * (2 if code == "incomplete_pagination" else 1)


def test_postgres_imports_metrics_corrections_and_disconnect(client):
    register(client)
    assert client.post(f"{PREFIX}/connect").status_code == 409
    assert client.post(f"{PREFIX}/sync").status_code == 409
    assert upload(client, "products", PRODUCTS).status_code == 409
    enable(client)
    result = upload(client, "orders", ORDER_HEADER + FIRST + PENDING + CANCELLED + UNKNOWN_PAYMENT)
    assert result.status_code == 200, result.text
    assert client.get(f"{PREFIX}/products").json() == []
    for _ in range(2):
        result = upload(client, "products", PRODUCTS)
        assert result.status_code == 200, result.text
    result = upload(client, "products", xlsx(["external_id", "name"], ["02", "Сыр"]), "xlsx")
    assert result.status_code == 200, result.text
    status = client.get(PREFIX).json()
    assert status["counts"] == {"products": 2, "orders": 4, "promotions": 0}
    assert status["last_success_at"] and status["active"] and not status["api_available"]
    assert client.get(f"{PREFIX}/seller").json()["source"] == "farmer_declared"
    assert "secret" not in client.get(f"{PREFIX}/products").text
    metrics = client.get(f"{PREFIX}/metrics").json()
    assert metrics["summary"]["recognized_revenue"] == "600.00"
    assert metrics["summary"]["average_order_value"] == "600.00"
    assert metrics["summary"]["paid_orders"] == 2
    assert metrics["summary"]["unmeasured_completed_orders"] == 1
    assert metrics["summary"]["cancellation_rate"] == "0.2500"
    assert metrics["sales_by_day"] == [
        {"day": "2026-12-04", "orders": 1, "recognized_revenue": "600.00"}
    ]
    assert metrics["product_ranking"][0]["units_before_returns"] == "2.000"
    assert metrics["product_ranking"][0]["reported_line_revenue"] == "600.00"
    corrected = FIRST.replace("2026-12-05", "2026-12-06").replace(
        "completed,paid,600,", "completed,partially_refunded,600,100"
    )
    corrected = corrected.replace("01,0001,2,300,600", "02,0001,1,300,300")
    assert upload(client, "orders", ORDER_HEADER + corrected).status_code == 200
    stale = upload(client, "orders", ORDER_HEADER + FIRST)
    assert stale.status_code == 200 and stale.json()["imported"] == 0
    orders = client.get(f"{PREFIX}/orders").json()
    order = next(row for row in orders if row["external_id"] == "s1")
    assert [item["external_id"] for item in order["items"]] == ["02"]
    metrics = client.get(f"{PREFIX}/metrics").json()
    assert metrics["summary"]["recognized_revenue"] == "500.00"
    assert metrics["product_ranking"][0]["reported_line_revenue"] is None
    assert client.delete(PREFIX).status_code == 204
    assert client.get(PREFIX).json()["active"] is False
    assert upload(client, "products", PRODUCTS).status_code == 409
    assert len(client.get(f"{PREFIX}/orders").json()) == 4
    enable(client)
    assert client.get(PREFIX).json()["counts"] == status["counts"]


def test_failure_is_atomic_and_tenants_are_isolated(client, monkeypatch):
    assert client.get(PREFIX).status_code == 401
    farmer = register(client)
    enable(client)
    # Validation rejects the whole file even when earlier rows are valid.
    result = upload(client, "products", PRODUCTS + "0002,Сыр,Сыр,-2,,,secret\n")
    assert result.status_code == 422 and "Строка 3" in result.json()["detail"]
    assert client.get(f"{PREFIX}/products").json() == []
    assert client.get(PREFIX).json()["last_success_at"] is None
    # Simulate a database failure after inserting rows, before updating the job and cursor.
    original = storage.persist

    def fail_after_write(*args):
        original(*args)
        raise errors.CheckViolation("private db failure")

    with monkeypatch.context() as context:
        context.setattr(storage, "persist", fail_after_write)
        result = upload(client, "products", PRODUCTS)
        assert result.status_code == 503 and "private" not in result.text
    assert client.get(f"{PREFIX}/products").json() == []
    errors_log = client.get(f"{PREFIX}/errors").json()
    assert {job["error_code"] for job in errors_log} == {"sync_failed", "invalid_file"}
    assert upload(client, "products", PRODUCTS).status_code == 200
    assert upload(client, "orders", ORDER_HEADER + FIRST).status_code == 200
    register(client)
    for endpoint in ("orders", "products", "errors", "sync"):
        assert client.get(f"{PREFIX}/{endpoint}").json() == []
    assert client.get(f"{PREFIX}/seller").json() is None
    assert client.get(f"{PREFIX}/metrics").json()["summary"]["recognized_revenue"] is None
    enable(client)
    assert upload(client, "products", PRODUCTS.replace("Мёд", "Сыр")).status_code == 200
    assert client.get(f"{PREFIX}/products").json()[0]["name"] == "Сыр"
    assert (
        client.post("/api/auth/login", json={"email": farmer, "password": PASSWORD}).status_code
        == 200
    )
    assert client.get(f"{PREFIX}/products").json()[0]["name"] == "Мёд"


def test_pipeline_only_advances_checkpoint_after_success(client):
    register(client)
    account = client.get("/api/auth/me").json()["id"]
    enable(client)
    pool = main.app.state.pool
    with pool.connection() as conn:
        conn.execute(
            "UPDATE connected_marketplaces SET mode = 'api' WHERE account_id = %s", (account,)
        )
    seen = []

    class TestProvider:
        async def get_seller(self):
            return None

        async def get_products(self, cursor):
            seen.append(cursor)
            return Batch([Product(external_id="one", name="Test product")], str(len(seen)))

        async def get_orders(self, cursor):
            return None

        async def get_customers(self):
            return None

        async def get_promotions(self, cursor):
            if len(seen) == 2:
                raise IntegrationError("rate_limited", "Try again later")

    provider = TestProvider()
    asyncio.run(storage.run_sync(pool, account, provider, source="api", full=True))
    with pytest.raises(IntegrationError, match="Try again later"):
        asyncio.run(storage.run_sync(pool, account, provider, source="api"))
    asyncio.run(storage.run_sync(pool, account, provider, source="api"))
    assert seen == [None, "1", "1"]
    with pool.connection() as conn:
        assert (
            conn.execute(
                "SELECT cursor FROM marketplace_sync_cursors WHERE account_id = %s", (account,)
            ).fetchone()["cursor"]
            == "3"
        )
    assert len(client.get(f"{PREFIX}/products").json()) == 1
    assert client.get(f"{PREFIX}/errors").json()[0]["error_code"] == "rate_limited"


def test_chat_uses_marketplace_aggregates_for_the_current_farmer(client, monkeypatch):
    register(client)
    enable(client)
    assert upload(client, "orders", ORDER_HEADER + FIRST).status_code == 200
    contexts = []

    def model(url, **request):
        context = request["json"]["messages"][-1]["content"].split("\n\nВопрос:")[0]
        contexts.append(json.loads(context.removeprefix("Контекст кабинета: "))["svoe_rodnoe"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "По загруженным заказам."}}]},
        )

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://model.example")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr("kapustochka.chat.httpx.post", model)
    assert client.post("/api/chat", json={"text": "Сколько выручки по заказам?"}).status_code == 200
    register(client)
    assert client.post("/api/chat", json={"text": "Сколько выручки по заказам?"}).status_code == 200
    assert contexts[0]["summary"]["recognized_revenue"] == "600.00"
    assert contexts[0]["acquisition"] == "file" and contexts[1] is None


def test_interrupted_import_recovers_and_cannot_commit_late(client):
    register(client)
    enable(client)
    account = client.get("/api/auth/me").json()["id"]
    pool = main.app.state.pool
    old_job, _ = storage.start_job(pool, account, "products", "file", False)
    assert upload(client, "products", PRODUCTS).status_code == 409
    with pool.connection() as conn:
        conn.execute(
            "UPDATE marketplace_sync_jobs SET started_at = now() - interval '16 minutes' WHERE id = %s",
            (old_job,),
        )
    assert client.get(f"{PREFIX}/sync").json()[0]["error_code"] == "interrupted"
    assert upload(client, "products", PRODUCTS).status_code == 200
    with pytest.raises(IntegrationError) as failure:
        storage.finish_job(pool, account, old_job, "file", storage.Dataset())
    assert failure.value.code == "sync_interrupted"
    assert client.get(f"{PREFIX}/errors").json()[0]["error_code"] == "interrupted"


def test_imported_sales_and_views_reach_the_workspace_without_mixing_sources(client):
    register(client)
    enable(client)
    assert upload(client, "products", PRODUCTS).status_code == 200
    assert upload(client, "orders", ORDER_HEADER + FIRST + PENDING).status_code == 200
    views = "product_id,day,views\n0001,2026-12-04,20\n0001,2026-12-06,0\n"
    assert upload(client, "views", views).json()["imported"] == 2
    assert upload(client, "views", views.replace(",20\n", ",25\n")).status_code == 200
    assert upload(client, "views", views + "0001,2026-12-04,10\n").status_code == 422
    assert client.get(PREFIX).json()["view_rows"] == 2

    records = client.get("/api/data").json()
    product = next(row for row in records["products"] if row["external_id"] == "0001")
    assert product["source"] == "marketplace"
    assert records["sales"][0]["product_id"] == product["id"]
    assert (
        client.put(
            f"/api/products/{product['id']}/planning",
            json={"unit_cost": "235.50", "stock_threshold": 5},
        ).status_code
        == 204
    )

    analytical = client.get("/api/analytics", params={"product": product["id"]}).json()
    assert analytical["source"] == "marketplace"
    assert analytical["summary"] == {
        "units": 2,
        "orders": 1,
        "views": 25,
        "revenue": 600,
        "average_order": 600,
    }
    series = {row["day"]: row for row in analytical["product_series"]}
    assert series["2026-12-04"]["orders"] == 1
    assert series["2026-12-05"]["views"] is None
    assert series["2026-12-06"]["views"] == 0
    assert analytical["products"][0]["unit_contribution"] == 84.50
    assert client.get("/api/analytics?source=farm").json()["summary"]["revenue"] is None
    assert client.get("/api/analytics?source=farm").json()["summary"]["views"] is None

    action = next(
        row
        for row in client.get("/api/today").json()["actions"]
        if row["target_id"] == product["id"]
    )
    assert action["rule"] == "missing_description"
    assert (
        client.post(
            f"/api/actions/{action['id']}/confirm",
            json={"expected_day": "2026-12-16", "text": "Описание"},
        ).status_code
        == 200
    )
    (stored_product,) = client.get(f"{PREFIX}/products").json()
    assert stored_product["description"] is None
    assert any(
        row.get("description_draft") == "Описание"
        for row in client.get("/api/data").json()["products"]
    )

    register(client)
    assert client.get("/api/analytics?source=marketplace").json()["products"] == []
    assert (
        client.put(f"/api/products/{product['id']}/planning", json={"unit_cost": 1}).status_code
        == 404
    )


def test_sales_alert_requires_complete_marketplace_weeks_and_accepts_zero_orders(client):
    register(client)
    enable(client)
    assert upload(client, "products", PRODUCTS).status_code == 200
    assert upload(client, "orders", ORDER_HEADER + FIRST).status_code == 200
    assert "sales_drop" not in {row["rule"] for row in client.get("/api/today").json()["actions"]}

    assert (
        client.put(
            "/api/analytics/coverage", json={"starts": "2026-12-02", "ends": "2026-12-15"}
        ).status_code
        == 204
    )
    actions = client.get("/api/today").json()["actions"]
    decline = next(row for row in actions if row["rule"] == "sales_drop")
    assert decline["summary"]["metric"]["value"] == -100
    assert client.get("/api/analytics").json()["series"][-1]["orders"] == 0

    assert upload(client, "orders", ORDER_HEADER + UNKNOWN_PAYMENT).status_code == 200
    assert "sales_drop" not in {row["rule"] for row in client.get("/api/today").json()["actions"]}
    analytics = client.get("/api/analytics").json()
    assert analytics["order_gaps"] == 1
    assert analytics["series"][-1]["orders"] is None
