from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from uuid import uuid4

from kapustochka import main

TODAY = date(2026, 12, 16)
PASSWORD = "local-test-password"


def register(client, *, demo=False):
    email = f"farm-{uuid4().hex}@example.test"
    result = client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "farm_name": "Ферма", "demo": demo},
    )
    assert result.status_code == 201, result.text
    assert "HttpOnly" in result.headers["set-cookie"]
    return email


def dashboard(client):
    response = client.get("/api/today")
    assert response.status_code == 200, response.text
    return response.json()


def test_cancel_is_read_only_confirm_is_atomic_and_slot_persists(client, monkeypatch):
    register(client, demo=True)
    records = client.get("/api/data").json()
    day = dashboard(client)
    action = day["actions"][0]
    assert (action["rule"], action["slot"], action["status"]) == ("promotion_due", 1, "pending")

    # Opening and canceling the preview only reads Today and the farm.
    assert dashboard(client)["actions"][0] == action
    assert client.get("/api/data").json() == records
    assert client.get("/api/journal").json()["entries"] == []

    path = f"/api/actions/{action['id']}/confirm"
    body = {"expected_day": day["day"]}
    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda _: client.post(path, json=body).status_code, range(2)))
    assert statuses == [200, 200]
    new_records = client.get("/api/data").json()
    original_promotion = records["promotions"][0]
    new_promotion = new_records["promotions"][0]
    assert new_promotion == original_promotion | {"status": "ready"}
    assert dashboard(client)["actions"][0] == action | {"status": "confirmed"}
    journal = client.get("/api/journal").json()["entries"]
    assert len(journal) == 1
    assert journal[0]["before_state"] == original_promotion
    assert journal[0]["after_state"] == new_promotion

    monkeypatch.setattr(main, "business_day", lambda: TODAY + timedelta(days=1))
    assert action["id"] not in [item["id"] for item in dashboard(client)["actions"]]
    pending = dashboard(client)["actions"][0]
    stale = client.post(f"/api/actions/{pending['id']}/confirm", json=body)
    assert stale.status_code == 409


def test_cards_are_recomputed_after_feedback_and_sparse_sales_confirmation(client):
    register(client, demo=True)
    day = dashboard(client)
    declined = day["actions"][0]
    assert (
        client.post(
            f"/api/actions/{declined['id']}/dismiss", json={"text": "Переносим запуск"}
        ).status_code
        == 200
    )
    updated = dashboard(client)["actions"]
    assert declined["id"] not in [item["id"] for item in updated]
    assert client.get("/api/data").json()["promotions"][0]["status"] == "planned"
    assert client.get("/api/journal").json()["entries"][0]["feedback"] == "Переносим запуск"
    sparse = next(item for item in updated if item["rule"] == "sparse_sales")
    assert "недостаточно" in sparse["limit"]
    path = f"/api/actions/{sparse['id']}/confirm"
    assert client.post(path, json={"expected_day": day["day"]}).status_code == 422
    assert len(client.get("/api/data").json()["sales"]) == 7
    response = client.post(path, json={"expected_day": day["day"], "quantity": 2, "revenue": 0})
    assert response.status_code == 200, response.text
    assert len(client.get("/api/data").json()["sales"]) == 8
    confirmed = next(item for item in dashboard(client)["actions"] if item["id"] == sparse["id"])
    assert confirmed["status"] == "confirmed"
    assert confirmed["slot"] == sparse["slot"]


def test_stale_promotion_confirmation_preserves_the_edited_record(client):
    register(client, demo=True)
    day = dashboard(client)
    action = day["actions"][0]
    (promotion,) = client.get("/api/data").json()["promotions"]
    changes = {key: value for key, value in promotion.items() if key != "id"}
    changes["status"] = "completed"
    response = client.put(f"/api/data/promotions/{promotion['id']}", json=changes)
    assert response.status_code == 200, response.text

    result = client.post(f"/api/actions/{action['id']}/confirm", json={"expected_day": day["day"]})

    assert result.status_code == 409, result.text
    assert client.get("/api/data").json()["promotions"] == [promotion | {"status": "completed"}]
    assert client.get("/api/journal").json()["entries"] == []


def test_confirmed_sales_review_survives_product_edits(client):
    register(client, demo=True)
    day = dashboard(client)
    action = next(item for item in day["actions"] if item["rule"] == "sales_drop")
    products = client.get("/api/data").json()["products"]
    product = next(item for item in products if item["id"] == action["target_id"])
    body = {"expected_day": day["day"], "text": "Проверить наличие на витрине"}

    response = client.post(f"/api/actions/{action['id']}/confirm", json=body)
    assert response.status_code == 200, response.text
    (entry,) = client.get("/api/journal").json()["entries"]
    reviewed = product | {"sales_review": body["text"]}
    assert entry["before_state"] == product
    assert entry["after_state"] == reviewed

    changes = {key: value for key, value in product.items() if key != "id"}
    changes["stock"] = 20
    updated = client.put(f"/api/data/products/{product['id']}", json=changes)

    assert updated.status_code == 200, updated.text
    assert updated.json() == reviewed | {"stock": 20}
    assert client.get("/api/journal").json()["entries"] == [entry]


def test_segment_follow_up_requires_text_and_is_saved_once(client):
    register(client)
    segment = {
        "name": "Постоянные покупатели",
        "customers": 5,
        "repeat_customers": 2,
        "follow_up": "",
    }
    created = client.post("/api/data/segments", json=segment)
    assert created.status_code == 201, created.text
    day = dashboard(client)
    (action,) = day["actions"]
    assert action["rule"] == "segment_follow_up"
    path = f"/api/actions/{action['id']}/confirm"
    body = {"expected_day": day["day"]}

    assert client.post(path, json=body | {"text": "   "}).status_code == 422
    assert client.get("/api/data").json()["segments"] == [created.json()]
    assert client.get("/api/journal").json()["entries"] == []

    plan = "Подготовить предложение для повторной покупки"
    result = client.post(path, json=body | {"text": plan})
    assert result.status_code == 200, result.text
    retry = client.post(path, json=body | {"text": "Другой план"})
    assert retry.status_code == 200, retry.text
    assert retry.json() == result.json()
    saved = created.json() | {"follow_up": plan}
    assert client.get("/api/data").json()["segments"] == [saved]
    (entry,) = client.get("/api/journal").json()["entries"]
    assert entry["before_state"] == created.json()
    assert entry["after_state"] == saved


def test_accounts_are_isolated_and_farm_edits_persist_after_sign_in(client):
    assert client.get("/api/data").status_code == 401
    first = register(client)
    assert all(not records for records in client.get("/api/data").json().values())
    payload = {"name": "Капуста", "description": "", "stock": 10, "price": 80}
    response = client.post("/api/data/products", json=payload)
    assert response.status_code == 201, response.text
    product_id = response.json()["id"]
    recommendation = next(
        item for item in dashboard(client)["actions"] if item["rule"] == "missing_description"
    )
    assert (
        client.post(
            f"/api/actions/{recommendation['id']}/confirm",
            json={"expected_day": TODAY.isoformat(), "text": "Кочан 1 кг"},
        ).status_code
        == 200
    )
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/data").status_code == 401
    register(client)
    assert client.get("/api/data").json()["products"] == []
    assert client.put(f"/api/data/products/{product_id}", json=payload).status_code == 404
    assert (
        client.post("/api/auth/login", json={"email": first, "password": PASSWORD}).status_code
        == 200
    )
    assert client.get("/api/data").json()["products"] == [
        {"id": product_id, **(payload | {"description": "Кочан 1 кг"})}
    ]
    response = client.post(
        "/api/data/sales",
        json={"product_id": product_id, "day": TODAY.isoformat(), "quantity": 1, "revenue": 80},
    )
    assert response.status_code == 201, response.text
    assert client.delete(f"/api/data/products/{product_id}").status_code == 409


def test_chat_uses_only_current_account_context_and_preserves_history(client, monkeypatch):
    register(client, demo=True)
    action = dashboard(client)["actions"][0]

    def explain(question, actions, selected, history, demo, marketplace):
        assert question == "Почему акция первая?"
        assert actions[0] == selected == action
        assert history == []
        assert demo is True
        assert marketplace is None
        return "Старт завтра, а акция ещё запланирована."

    monkeypatch.setattr(main, "patrick_reply", explain)
    result = client.post(
        "/api/chat", json={"text": "Почему акция первая?", "action_id": action["id"]}
    )
    assert result.status_code == 200, result.text
    assert [row["role"] for row in result.json()] == ["user", "assistant"]
    assert result.json() == client.get("/api/chat").json()

    register(client)
    assert client.get("/api/chat").json() == []
    result = client.post(
        "/api/chat", json={"text": "Почему акция первая?", "action_id": action["id"]}
    )
    assert result.status_code == 409


def test_foreign_origins_are_rejected_before_registration(client):
    credentials = {
        "email": "origin-test@example.test",
        "password": PASSWORD,
        "farm_name": "Ферма",
        "demo": False,
    }
    request = "/api/auth/register"
    assert (
        client.post(request, json=credentials, headers={"Origin": "http://other.test"}).status_code
        == 403
    )
    assert (
        client.post(request, json=credentials, headers={"Origin": "http://testserver"}).status_code
        == 201
    )


def test_restore_dismissed_brings_back_the_same_action_without_resetting_records(client):
    register(client, demo=True)
    day = dashboard(client)
    first, second = day["actions"][:2]
    confirmation = client.post(
        f"/api/actions/{first['id']}/confirm", json={"expected_day": day["day"]}
    )
    assert confirmation.status_code == 200
    records = client.get("/api/data").json()
    path = f"/api/actions/{second['id']}/dismiss"
    assert client.post(path, json={"text": "Первая причина"}).status_code == 200
    updated = dashboard(client)
    assert updated["has_dismissed"] is True
    assert second["id"] not in [item["id"] for item in updated["actions"]]

    response = client.post("/api/journal/restore-dismissed")
    assert response.status_code == 200, response.text
    assert response.json() == {"restored": 1}
    restored = dashboard(client)
    assert restored["has_dismissed"] is False
    assert restored["actions"][0] == first | {"status": "confirmed"}
    assert restored["actions"][1] == second
    assert client.get("/api/data").json() == records
    assert client.post("/api/journal/restore-dismissed").json() == {"restored": 0}

    assert client.post(path, json={"text": "Новая причина"}).status_code == 200
    log = client.get("/api/journal").json()["entries"]
    dismissed = [entry for entry in log if entry["action_id"] == second["id"]]
    assert [entry["feedback"] for entry in dismissed] == ["Новая причина", "Первая причина"]
    assert dismissed[0]["restored_at"] is None
    assert dismissed[1]["restored_at"] is not None


def test_restore_from_an_empty_today_recovers_the_original_shortlist(client):
    register(client, demo=True)
    original = dashboard(client)["actions"]
    for _ in range(6):
        action = dashboard(client)["actions"][0]
        response = client.post(f"/api/actions/{action['id']}/dismiss", json={})
        assert response.status_code == 200, response.text
    empty = dashboard(client)
    assert empty["actions"] == []
    assert empty["has_dismissed"] is True

    assert client.post("/api/journal/restore-dismissed").json() == {"restored": 6}
    assert dashboard(client)["actions"] == original
    journal = client.get("/api/journal").json()
    assert len(journal["entries"]) == 6
    assert all(entry["restored_at"] for entry in journal["entries"])
    assert journal["has_dismissed"] is False
