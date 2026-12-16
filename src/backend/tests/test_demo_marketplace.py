from time import monotonic, sleep
from uuid import UUID

import httpx
from fastapi.testclient import TestClient
from test_api import TODAY, register

from kapustochka import demo_api, demo_import, main

TOKEN = "test-token-with-at-least-thirty-two-characters"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_demo_api_persists_synthetic_dataset_for_each_farm(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_MARKETPLACE_TOKEN", TOKEN)
    monkeypatch.setenv("DEMO_MARKETPLACE_DB", str(tmp_path / "farmers.sqlite3"))
    first = f"/v1/farms/{UUID(int=42)}"
    second = f"/v1/farms/{UUID(int=43)}"
    with TestClient(demo_api.app) as service:
        assert service.get("/health").status_code == 200
        assert service.get("/docs").status_code == 404
        assert service.get(first).status_code == 401
        assert service.put(first, json={"registered_on": "2026-12-16"}).status_code == 401
        assert service.get(first, headers=AUTH).status_code == 404
        for path in (first, second):
            assert (
                service.put(path, headers=AUTH, json={"registered_on": "2026-12-16"}).status_code
                == 204
            )
        sample = service.get(first, headers=AUTH).json()
        alternative = service.get(second, headers=AUTH).json()
        assert sample["synthetic"] is True
        assert sample["seller"]["external_id"] != alternative["seller"]["external_id"]
        assert sample["products"] != alternative["products"]
        product_ids = {row["external_id"] for row in sample["products"]}
        assert all(
            item["product_id"] in product_ids
            for order in sample["orders"]
            for item in order["items"]
        )
        assert {order["status"] for order in sample["orders"]} == {
            "pending",
            "processing",
            "completed",
            "cancelled",
        }
        assert any(order["payment_status"] == "refunded" for order in sample["orders"])
        assert (
            service.put(first, headers=AUTH, json={"registered_on": "2027-01-01"}).status_code
            == 204
        )
    with TestClient(demo_api.app) as service:
        assert service.get(first, headers=AUTH).json() == sample


def eventually(check):
    deadline = monotonic() + 6
    while monotonic() < deadline:
        if result := check():
            return result
        sleep(0.03)
    raise AssertionError("Demo import did not complete before the test deadline")


def test_registration_imports_only_demo_accounts_and_recovers(database_url, tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("DEMO_MARKETPLACE_TOKEN", TOKEN)
    monkeypatch.setenv("DEMO_MARKETPLACE_URL", "http://demo-marketplace.test")
    monkeypatch.setenv("DEMO_MARKETPLACE_DB", str(tmp_path / "farmers.sqlite3"))
    monkeypatch.setattr(main, "business_day", lambda: TODAY)
    calls = []

    with TestClient(demo_api.app) as service:

        def transport(request):
            calls.append((request.method, request.url.path))
            assert request.headers["Authorization"] == AUTH["Authorization"]
            if len(calls) == 1:
                raise httpx.ConnectError("Service restarting", request=request)
            result = service.request(
                request.method,
                request.url.path,
                content=request.content,
                headers=dict(request.headers),
            )
            return httpx.Response(result.status_code, content=result.content)

        monkeypatch.setattr(
            demo_import,
            "Client",
            lambda **kwargs: httpx.Client(
                transport=httpx.MockTransport(transport),
                **kwargs,
            ),
        )
        with TestClient(main.app) as client:
            register(client, demo=True)
            first = client.get("/api/auth/me").json()["id"]

            def status_is(state):
                result = client.get("/api/demo-marketplace").json()
                return result if result["status"] == state else None

            eventually(lambda: status_is("retrying"))
            with main.app.state.pool.connection() as conn:
                conn.execute(
                    "UPDATE demo_marketplace_imports SET next_attempt_at = now() WHERE account_id = %s",
                    (first,),
                )
            imported = eventually(lambda: status_is("imported"))
            data = client.get("/api/data").json()
            assert imported["synthetic"] is True
            assert imported["summary"]["sales_count"] == len(data["sales"])
            assert imported["summary"]["product_count"] == len(data["products"])
            assert float(imported["summary"]["sales_total"]) == sum(
                sale["revenue"] for sale in data["sales"]
            )
            today = client.get("/api/today").json()
            assert not today["demo_import_pending"]
            assert [action["rule"] for action in today["actions"]] == [
                "promotion_due",
                "sales_drop",
                "missing_description",
            ]
            assert len([call for call in calls if call == ("GET", f"/v1/farms/{first}")]) == 1

            register(client)
            second = client.get("/api/auth/me").json()["id"]
            eventually(lambda: service.get(f"/v1/farms/{second}", headers=AUTH).status_code == 200)
            assert client.get("/api/demo-marketplace").status_code == 404
            assert client.get("/api/data").json() == {
                "products": [],
                "sales": [],
                "promotions": [],
                "segments": [],
            }
            assert all(call != ("GET", f"/v1/farms/{second}") for call in calls)


def test_demo_generator_varies_material_facts():
    from kapustochka.demo_marketplace import generate_snapshot

    snapshots = [generate_snapshot(UUID(int=number), TODAY) for number in range(10)]
    assert len({tuple(product.price for product in sample.products) for sample in snapshots}) > 1
    assert all(sample.synthetic for sample in snapshots)
