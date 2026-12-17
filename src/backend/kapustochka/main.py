import hashlib
import hmac
import os
import secrets
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated
from uuid import uuid4
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import ValidationError

from . import sales_workspace
from .chat import patrick_reply
from .demo import demo_records
from .demo_import import demo_import_worker, import_status
from .integrations.svoe_rodnoe import analytics as marketplace_analytics
from .integrations.svoe_rodnoe import storage as marketplace_storage
from .integrations.svoe_rodnoe.files import (
    MAX_BYTES,
    TEMPLATES,
    FileDomain,
    FileFormat,
    FileProvider,
)
from .integrations.svoe_rodnoe.provider import IntegrationError
from .models import (
    MODELS,
    ActionInput,
    Credentials,
    Feedback,
    Kind,
    ProductPlanning,
    Question,
    RecordId,
    Registration,
    SalesCoverage,
)
from .recommendations import rank
from .storage import (
    chat_for,
    excluded_actions,
    get_record,
    has_dismissed_actions,
    insert_record,
    journal_for,
    lock_account,
    replace_record,
)

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env")
DATABASE_URL = "postgresql://kapustochka:kapustochka-local@127.0.0.1:55432/kapustochka"
COOKIE = "kapustochka_session"
SESSION_LIFETIME = timedelta(days=7)
FARM_TIME = ZoneInfo(os.getenv("APP_TIME_ZONE", "Europe/Moscow"))
SCHEMA = Path(__file__).with_name("schema.sql")
MIGRATIONS = Path(__file__).with_name("migrations")


def business_day() -> date:
    return datetime.now(FARM_TIME).date()


def hash_password(password: str, salt: bytes) -> str:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024 * 1024
    ).hex()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@asynccontextmanager
async def lifespan(app: FastAPI):
    with ConnectionPool(
        os.getenv("DATABASE_URL", DATABASE_URL),
        kwargs={"row_factory": dict_row, "options": "-c timezone=UTC"},
        min_size=1,
        max_size=8,
        open=False,
    ) as pool:
        pool.wait(timeout=10)
        with pool.connection() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(3141501)")
            conn.execute(SCHEMA.read_text())
            for migration in sorted(MIGRATIONS.glob("*.sql")):
                conn.execute(migration.read_text())
        app.state.pool = pool
        async with demo_import_worker(pool, FARM_TIME) as enabled:
            app.state.demo_marketplace_enabled = enabled
            yield


app = FastAPI(title="Капусточка", lifespan=lifespan)


@app.middleware("http")
async def protect_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and origin:
        host = request.headers.get("host")
        if origin not in {f"http://{host}", f"https://{host}"}:
            return JSONResponse({"detail": "Запрос с другого сайта отклонён."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def incorrect_request(request: Request, error: RequestValidationError):
    for item in error.errors():
        if isinstance(reason := item.get("ctx", {}).get("error"), ValueError):
            return JSONResponse({"detail": str(reason)}, status_code=422)
    return JSONResponse({"detail": "Проверьте значения в форме."}, status_code=422)


def connection(request: Request) -> Iterator[Connection]:
    with request.app.state.pool.connection() as conn:
        yield conn


DB = Annotated[Connection, Depends(connection, scope="function")]


def current_account(request: Request):
    token = request.cookies.get(COOKIE, "")
    if token and len(token) < 100:
        with request.app.state.pool.connection() as conn:
            account = conn.execute(
                """
                SELECT a.id, a.email, a.farm_name, a.demo
                FROM farm_accounts a JOIN sessions s ON s.account_id = a.id
                WHERE s.token_hash = %s AND s.expires_at > now()
                """,
                (token_hash(token),),
            ).fetchone()
        if account:
            return account
    raise HTTPException(401, "Войдите в личный кабинет.")


Account = Annotated[dict, Depends(current_account, scope="function")]


def set_session(conn, response, account_id):
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM sessions WHERE expires_at <= now()")
    conn.execute(
        "INSERT INTO sessions (token_hash, account_id, expires_at) VALUES (%s, %s, %s)",
        (token_hash(token), account_id, datetime.now(UTC) + SESSION_LIFETIME),
    )
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=os.getenv("COOKIE_SECURE") == "1",
    )


@app.post("/api/auth/register", status_code=201)
def register(body: Registration, response: Response, conn: DB, request: Request):
    account_id = uuid4()
    email = body.email.lower()
    salt = secrets.token_bytes(16)
    password = f"{salt.hex()}:{hash_password(body.password, salt)}"
    try:
        conn.execute(
            "INSERT INTO farm_accounts (id, email, password_hash, farm_name, demo) VALUES (%s, %s, %s, %s, %s)",
            (account_id, email, password, body.farm_name, body.demo),
        )
    except UniqueViolation as error:
        raise HTTPException(409, "Аккаунт с такой почтой уже существует.") from error
    if request.app.state.demo_marketplace_enabled:
        conn.execute(
            "INSERT INTO demo_marketplace_imports (account_id, registered_on) VALUES (%s, %s)",
            (account_id, business_day()),
        )
    elif body.demo:
        for kind, records in demo_records(business_day()).items():
            for record in records:
                record_id = record.pop("id")
                insert_record(conn, account_id, kind, record, record_id)
    set_session(conn, response, account_id)
    return {"id": account_id, "email": email, "farm_name": body.farm_name, "demo": body.demo}


@app.post("/api/auth/login")
def login(body: Credentials, response: Response, conn: DB):
    account = conn.execute(
        "SELECT id, email, password_hash, farm_name, demo FROM farm_accounts WHERE email = %s",
        (body.email.lower(),),
    ).fetchone()
    salt, expected = account.pop("password_hash").split(":") if account else ("0" * 32, "0" * 128)
    actual = hash_password(body.password, bytes.fromhex(salt))
    if not hmac.compare_digest(actual, expected) or not account:
        raise HTTPException(401, "Неверная почта или пароль.")
    set_session(conn, response, account["id"])
    return account


@app.post("/api/auth/logout", status_code=204)
def logout(request: Request, response: Response, conn: DB):
    token = request.cookies.get(COOKIE, "")
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash(token),))
    response.delete_cookie(COOKIE, secure=os.getenv("COOKIE_SECURE") == "1", httponly=True)


@app.get("/api/auth/me")
def me(account: Account):
    return account


@app.get("/api/data")
def data(account: Account, conn: DB):
    lock_account(conn, account["id"])
    return sales_workspace.workspace_records(conn, account["id"], FARM_TIME.key)


@app.get("/api/analytics")
def sales_analytics(
    account: Account,
    conn: DB,
    days: Annotated[int, Query(ge=7, le=90)] = 14,
    source: Annotated[str | None, Query(pattern=r"^(farm|marketplace)$")] = None,
    ending: date | None = None,
    product: RecordId | None = None,
):
    end = ending or business_day() - timedelta(days=1)
    if end > business_day() or end.toordinal() < days:
        raise HTTPException(422, "Выберите допустимую дату окончания периода.")
    start = end - timedelta(days=days - 1)
    lock_account(conn, account["id"])
    return sales_workspace.overview(
        conn, account["id"], FARM_TIME.key, start, end, source, account["demo"], product
    )


@app.put("/api/analytics/coverage", status_code=204)
def update_sales_coverage(body: SalesCoverage, account: Account, conn: DB):
    if body.starts > body.ends or body.ends >= business_day():
        raise HTTPException(422, "Укажите прошедший период с корректными датами.")
    lock_account(conn, account["id"])
    conn.execute(
        """
        INSERT INTO marketplace_sales_coverage (account_id, starts, ends) VALUES (%s, %s, %s)
        ON CONFLICT (account_id) DO UPDATE SET starts = EXCLUDED.starts, ends = EXCLUDED.ends
        """,
        (account["id"], body.starts, body.ends),
    )


@app.delete("/api/analytics/coverage", status_code=204)
def clear_sales_coverage(account: Account, conn: DB):
    lock_account(conn, account["id"])
    conn.execute("DELETE FROM marketplace_sales_coverage WHERE account_id = %s", (account["id"],))


@app.put("/api/products/{record_id}/planning", status_code=204)
def update_product_planning(record_id: RecordId, body: ProductPlanning, account: Account, conn: DB):
    account_id = account["id"]
    lock_account(conn, account_id)
    if record_id not in sales_workspace.marketplace_products(conn, account_id):
        get_record(conn, account_id, "products", record_id)
    conn.execute(
        """
        INSERT INTO product_planning (account_id, product_id, unit_cost, stock_threshold)
        VALUES (%s, %s, %s, %s) ON CONFLICT (account_id, product_id) DO UPDATE
        SET unit_cost = EXCLUDED.unit_cost, stock_threshold = EXCLUDED.stock_threshold
        """,
        (account_id, record_id, body.unit_cost, body.stock_threshold),
    )


def validated_data(conn, account_id, kind, body):
    try:
        data = MODELS[kind].model_validate(body).model_dump(mode="json")
    except ValidationError as error:
        message = error.errors()[0].get("ctx", {}).get("error")
        raise HTTPException(
            422, str(message) if message else "Проверьте значения в форме."
        ) from error
    if kind == "sales" or (
        kind == "promotions"
        and data["product_id"] not in sales_workspace.marketplace_products(conn, account_id)
    ):
        get_record(conn, account_id, "products", data["product_id"])
    if kind == "sales" and date.fromisoformat(data["day"]) > business_day():
        raise HTTPException(422, "Дата продажи не может быть в будущем.")
    return data


@app.post("/api/data/{kind}", status_code=201)
def create_record(kind: Kind, account: Account, conn: DB, body: Annotated[dict, Body()]):
    account_id = account["id"]
    lock_account(conn, account_id)
    return insert_record(conn, account_id, kind, validated_data(conn, account_id, kind, body))


@app.put("/api/data/{kind}/{record_id}")
def update_record(
    kind: Kind, record_id: RecordId, account: Account, conn: DB, body: Annotated[dict, Body()]
):
    account_id = account["id"]
    lock_account(conn, account_id)
    old = get_record(conn, account_id, kind, record_id)
    values = validated_data(conn, account_id, kind, body)
    if "sales_review" in old:
        values["sales_review"] = old["sales_review"]
    return replace_record(conn, account_id, kind, record_id, values)


@app.delete("/api/data/{kind}/{record_id}", status_code=204)
def delete_record(kind: Kind, record_id: RecordId, account: Account, conn: DB):
    account_id = account["id"]
    lock_account(conn, account_id)
    get_record(conn, account_id, kind, record_id)
    if (
        kind == "products"
        and conn.execute(
            """
        SELECT 1 FROM farm_records WHERE account_id = %s
        AND kind IN ('sales', 'promotions') AND data->>'product_id' = %s LIMIT 1
        """,
            (account_id, record_id),
        ).fetchone()
    ):
        raise HTTPException(409, "Сначала удалите или перенесите связанные продажи и акции.")
    conn.execute(
        "DELETE FROM farm_records WHERE account_id = %s AND kind = %s AND id = %s",
        (account_id, kind, record_id),
    )
    if kind == "products":
        conn.execute(
            "DELETE FROM product_planning WHERE account_id = %s AND product_id = %s",
            (account_id, record_id),
        )


def actions_for(conn, account_id, today):
    completed = {
        row["action"]["slot"]: row["action"] | {"status": "confirmed"}
        for row in conn.execute(
            """
            SELECT action FROM action_journal
            WHERE account_id = %s AND business_day = %s AND status = 'confirmed'
            """,
            (account_id, today),
        )
    }
    completed_targets = {(row["rule"], row["target_id"]) for row in completed.values()}
    records = sales_workspace.workspace_records(
        conn, account_id, FARM_TIME.key, since=today - timedelta(days=14)
    )
    coverage = sales_workspace.sales_coverage(conn, account_id)
    if coverage and sales_workspace.incomplete_orders(
        conn, account_id, FARM_TIME.key, today - timedelta(days=14), today - timedelta(days=1)
    ):
        coverage = None
    demo = conn.execute("SELECT demo FROM farm_accounts WHERE id = %s", (account_id,)).fetchone()[
        "demo"
    ]
    ranked = rank(
        records,
        today,
        excluded_actions(conn, account_id),
        coverage=coverage,
        demo=demo,
    )
    pending = iter(
        row for row in ranked if (row["rule"], row["target_id"]) not in completed_targets
    )
    actions = []
    for slot in range(1, 4):
        if slot in completed:
            actions.append(completed[slot])
        elif action := next(pending, None):
            actions.append(action | {"slot": slot, "status": "pending"})
    return actions


@app.get("/api/today")
def today(account: Account, conn: DB):
    day = business_day()
    account_id = account["id"]
    lock_account(conn, account_id)
    actions = actions_for(conn, account_id, day)
    return {
        "day": day,
        "actions": actions,
        "has_catalog": bool(actions)
        or conn.execute(
            """
            SELECT EXISTS (SELECT 1 FROM farm_records WHERE account_id = %s AND kind = 'products')
                OR EXISTS (SELECT 1 FROM marketplace_products WHERE account_id = %s AND data IS NOT NULL)
                AS present
            """,
            (account_id, account_id),
        ).fetchone()["present"],
        "has_dismissed": has_dismissed_actions(conn, account_id),
        "demo_import_pending": account["demo"]
        and import_status(conn, account_id)["status"] in {"pending", "retrying"},
    }


@app.get("/api/demo-marketplace")
def demo_marketplace_status(account: Account, conn: DB):
    if not account["demo"]:
        raise HTTPException(404, "Демо-источник недоступен для этого аккаунта.")
    return import_status(conn, account["id"]) | {"synthetic": True}


def journal_entry(conn, account_id, action_id, *, active_only=True):
    return conn.execute(
        """
        SELECT action, status, restored_at FROM action_journal
        WHERE account_id = %s AND action_id = %s AND (NOT %s OR restored_at IS NULL)
        ORDER BY entry_id DESC LIMIT 1
        """,
        (account_id, action_id, active_only),
    ).fetchone()


def pending_action(conn, account_id, day, action_id):
    for action in actions_for(conn, account_id, day):
        if action["id"] == action_id and action["status"] == "pending":
            return action
    raise HTTPException(409, "Рекомендации изменились. Обновите список действий.")


@app.post("/api/actions/{action_id}/confirm")
def confirm(action_id: RecordId, body: ActionInput, account: Account, conn: DB):
    account_id = account["id"]
    day = business_day()
    lock_account(conn, account_id)
    existing = journal_entry(conn, account_id, action_id)
    if existing and existing["status"] == "confirmed":
        return {"action": existing["action"], "status": "confirmed"}
    if body.expected_day != day:
        raise HTTPException(409, "Начался новый день. Откройте актуальную рекомендацию.")
    action = pending_action(conn, account_id, day, action_id)
    kind, record_id = action["kind"], action["target_id"]
    rule = action["rule"]
    imported = (
        sales_workspace.marketplace_products(conn, account_id).get(record_id)
        if kind == "products"
        else None
    )
    before = imported or get_record(conn, account_id, kind, record_id)
    if rule == "sparse_sales":
        if body.quantity is None or body.revenue is None:
            raise HTTPException(422, "Укажите количество и выручку.")
        after = insert_record(
            conn,
            account_id,
            "sales",
            {
                "product_id": record_id,
                "day": (day - timedelta(days=1)).isoformat(),
                "quantity": body.quantity,
                "revenue": body.revenue,
            },
        )
        before = None
    else:
        if action["input"] and not body.text:
            raise HTTPException(422, "Введите текст и повторите подтверждение.")
        field, value = {
            "promotion_due": ("status", "ready"),
            "missing_description": ("description", body.text),
            "sales_drop": ("sales_review", body.text),
            "segment_follow_up": ("follow_up", body.text),
            "low_stock": ("stock_plan", body.text),
        }[rule]
        if imported or rule == "low_stock":
            if field == "description":
                field = "description_draft"
            note_fields = {"description_draft", "sales_review", "stock_plan"}
            if field not in note_fields:
                raise HTTPException(409, "Это действие нельзя подтвердить для загруженного товара.")
            before = before | sales_workspace.planning_for(conn, account_id).get(record_id, {})
            conn.execute(
                f"""
                INSERT INTO product_planning (account_id, product_id, {field}) VALUES (%s, %s, %s)
                ON CONFLICT (account_id, product_id) DO UPDATE SET {field} = EXCLUDED.{field}
                """,
                (account_id, record_id, value),
            )
            after = before | {field: value}
        else:
            after = replace_record(conn, account_id, kind, record_id, before | {field: value})
        before = {"id": record_id, **before}
    action["status"] = "confirmed"
    conn.execute(
        """
        INSERT INTO action_journal
          (account_id, action_id, action, status, business_day, before_state, after_state)
        VALUES (%s, %s, %s, 'confirmed', %s, %s, %s)
        """,
        (
            account_id,
            action_id,
            Jsonb(jsonable_encoder(action)),
            day,
            Jsonb(jsonable_encoder(before)) if before else None,
            Jsonb(jsonable_encoder(after)),
        ),
    )
    return {"action": action, "status": "confirmed"}


@app.post("/api/actions/{action_id}/dismiss")
def dismiss(action_id: RecordId, body: Feedback, account: Account, conn: DB):
    account_id = account["id"]
    day = business_day()
    lock_account(conn, account_id)
    existing = journal_entry(conn, account_id, action_id)
    if existing and existing["status"] == "dismissed":
        return {"status": "dismissed"}
    action = pending_action(conn, account_id, day, action_id)
    conn.execute(
        """
        INSERT INTO action_journal (account_id, action_id, action, status, business_day, feedback)
        VALUES (%s, %s, %s, 'dismissed', %s, %s)
        """,
        (account_id, action_id, Jsonb(jsonable_encoder(action)), day, body.text),
    )
    return {"status": "dismissed"}


@app.get("/api/journal")
def journal(account: Account, conn: DB):
    account_id = account["id"]
    lock_account(conn, account_id)
    return {
        "entries": journal_for(conn, account_id),
        "has_dismissed": has_dismissed_actions(conn, account_id),
    }


@app.post("/api/journal/restore-dismissed")
def restore_dismissed(account: Account, conn: DB):
    account_id = account["id"]
    lock_account(conn, account_id)
    result = conn.execute(
        """
        UPDATE action_journal SET restored_at = now()
        WHERE account_id = %s AND status = 'dismissed' AND restored_at IS NULL
        """,
        (account_id,),
    )
    return {"restored": result.rowcount}


@app.get("/api/chat")
def chat_history(account: Account, conn: DB):
    return chat_for(conn, account["id"])


@app.post("/api/chat")
def chat(body: Question, account: Account, request: Request):
    # Return the DB connection before waiting on a call to the model.
    account_id = account["id"]
    pool = request.app.state.pool
    with pool.connection() as conn:
        lock_account(conn, account_id)
        actions = actions_for(conn, account_id, business_day())
        history = chat_for(conn, account_id, 10)
        selected = next((item for item in actions if item["id"] == body.action_id), None)
        if body.action_id and not selected:
            entry = journal_entry(conn, account_id, body.action_id, active_only=False)
            if not entry:
                raise HTTPException(409, "Рекомендация изменилась. Выберите актуальное действие.")
            selected = entry["action"] | {
                "status": "restored" if entry["restored_at"] else entry["status"]
            }

        marketplace = marketplace_analytics.recommendation_metrics(conn, account_id, FARM_TIME.key)

    answer = patrick_reply(body.text, actions, selected, history, account["demo"], marketplace)
    with pool.connection() as conn:
        lock_account(conn, account_id)
        conn.execute(
            """
            INSERT INTO chat_messages (account_id, role, content, action_id)
            VALUES (%s, 'user', %s, %s), (%s, 'assistant', %s, %s)
            """,
            (account_id, body.text, body.action_id, account_id, answer, body.action_id),
        )
        return chat_for(conn, account_id)


marketplace = APIRouter(prefix="/api/integrations/svoe-rodnoe", tags=["Svoe Rodnoe"])
PageLimit = Annotated[int, Query(ge=1, le=100)]
PageOffset = Annotated[int, Query(ge=0, le=1_000_000)]


@marketplace.get("")
def marketplace_status(account: Account, conn: DB):
    account_id = account["id"]
    source = marketplace_storage.connection_for(conn, account_id)
    available = marketplace_analytics.counts_for(conn, account_id)
    return {
        "api_available": False,
        "active": bool(source and source["active"]),
        "last_success_at": source["last_success_at"] if source else None,
        "counts": available,
        "view_rows": conn.execute(
            "SELECT count(*) AS rows FROM marketplace_product_views WHERE account_id = %s",
            (account_id,),
        ).fetchone()["rows"],
        "domains": {
            "products": "file",
            "orders": "file",
            "seller": "farmer_declared",
            "promotions": "unavailable",
            "customers": "unavailable",
        },
    }


@marketplace.post("/connect", status_code=409)
def marketplace_connect(account: Account):
    raise HTTPException(
        409,
        "Для прямого подключения требуется доступ к API от Россельхозбанка. Используйте импорт файла.",
    )


@marketplace.post("/file-source", status_code=204)
def marketplace_enable_file_source(account: Account, conn: DB):
    marketplace_storage.activate_file_source(conn, account["id"], account["farm_name"])


@marketplace.delete("", status_code=204)
def marketplace_disconnect(account: Account, conn: DB):
    marketplace_storage.disconnect(conn, account["id"])


@marketplace.post("/sync", status_code=409)
def marketplace_sync(account: Account):
    raise HTTPException(
        409, "Автоматическая загрузка с площадки недоступна. Загрузите новый CSV или XLSX."
    )


@marketplace.post("/imports/{domain}/{format}")
async def marketplace_import(
    domain: FileDomain, format: FileFormat, account: Account, request: Request
):
    if (
        request.headers.get("content-type", "").split(";", 1)[0].strip()
        != "application/octet-stream"
    ):
        raise HTTPException(415, "Отправьте файл CSV или XLSX как application/octet-stream.")
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Файл слишком большой. Лимит — 5 МБ.")
        content.extend(chunk)
    try:
        provider = FileProvider(bytes(content), format, domain, FARM_TIME)
        return await marketplace_storage.run_sync(
            request.app.state.pool,
            account["id"],
            provider,
            domain=domain,
            load_dataset=provider.load_views if domain == "views" else None,
        )
    except IntegrationError as error:
        statuses = {
            "invalid_file": 422,
            "source_disabled": 409,
            "sync_in_progress": 409,
            "sync_interrupted": 409,
        }
        raise HTTPException(statuses.get(error.code, 503), str(error)) from None


@marketplace.get("/imports/templates/{domain}")
def marketplace_template(domain: FileDomain, account: Account):
    return Response(
        "\ufeff" + TEMPLATES[domain] + "\r\n",
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="svoe-rodnoe-{domain}.csv"'},
    )


@marketplace.get("/sync")
def marketplace_sync_status(
    account: Account, conn: DB, limit: PageLimit = 1, offset: PageOffset = 0
):
    return marketplace_storage.import_history(conn, account["id"], limit=limit, offset=offset)


@marketplace.get("/errors")
def marketplace_errors(account: Account, conn: DB, limit: PageLimit = 10, offset: PageOffset = 0):
    return marketplace_storage.import_history(
        conn, account["id"], errors_only=True, limit=limit, offset=offset
    )


@marketplace.get("/seller")
def marketplace_seller(account: Account, conn: DB):
    return marketplace_storage.seller_for(conn, account["id"])


@marketplace.get("/products")
def marketplace_products(account: Account, conn: DB, limit: PageLimit = 50, offset: PageOffset = 0):
    return marketplace_analytics.list_products(conn, account["id"], limit, offset)


@marketplace.get("/orders")
def marketplace_orders(account: Account, conn: DB, limit: PageLimit = 50, offset: PageOffset = 0):
    return marketplace_analytics.list_orders(conn, account["id"], limit, offset)


@marketplace.get("/metrics")
def marketplace_metrics(account: Account, conn: DB):
    source = marketplace_storage.connection_for(conn, account["id"])
    return marketplace_analytics.metrics_for(conn, account["id"], FARM_TIME.key) | {
        "provider": "svoe_rodnoe",
        "acquisition": source["mode"] if source else None,
        "last_success_at": source["last_success_at"] if source else None,
        "customer_metrics": source["customer_metrics"] if source else None,
    }


app.include_router(marketplace)
