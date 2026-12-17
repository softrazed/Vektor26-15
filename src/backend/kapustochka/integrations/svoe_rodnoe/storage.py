import logging
from uuid import uuid4

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from starlette.concurrency import run_in_threadpool

from ...storage import lock_account
from .provider import Dataset, IntegrationError, Provider, Seller, sync_all

logger = logging.getLogger(__name__)
ACTIVE_JOB_TIMEOUT = "15 minutes"
INTERRUPTED_MESSAGE = "Импорт прерван. Загрузите файл повторно."


def connection_for(conn, account_id):
    return conn.execute(
        "SELECT * FROM connected_marketplaces WHERE account_id = %s",
        (account_id,),
    ).fetchone()


def put_seller(conn, account_id, seller, source):
    conn.execute(
        """
        INSERT INTO marketplace_sellers (account_id, external_id, data, source)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (account_id) DO UPDATE SET external_id = EXCLUDED.external_id,
            data = EXCLUDED.data, source = EXCLUDED.source, imported_at = now()
        """,
        (account_id, seller.external_id, Jsonb(seller.model_dump(mode="json")), source),
    )


def activate_file_source(conn, account_id, farm_name):
    lock_account(conn, account_id)
    conn.execute(
        """
        INSERT INTO connected_marketplaces (account_id) VALUES (%s)
        ON CONFLICT (account_id) DO UPDATE SET active = TRUE
        """,
        (account_id,),
    )
    if seller_for(conn, account_id) is None:
        put_seller(conn, account_id, Seller(farm_name=farm_name), "farmer_declared")


def disconnect(conn, account_id):
    lock_account(conn, account_id)
    conn.execute(
        "UPDATE connected_marketplaces SET active = FALSE WHERE account_id = %s", (account_id,)
    )
    conn.execute(
        """
        UPDATE marketplace_sync_jobs SET status = 'failed', finished_at = now(),
            error_code = 'source_disabled', error_message = 'Источник файлов отключён.'
        WHERE account_id = %s AND status = 'running'
        """,
        (account_id,),
    )


def seller_for(conn, account_id):
    row = conn.execute(
        "SELECT data, source, imported_at FROM marketplace_sellers WHERE account_id = %s",
        (account_id,),
    ).fetchone()
    return (
        (row["data"] | {"source": row["source"], "imported_at": row["imported_at"]})
        if row
        else None
    )


def import_history(conn, account_id, *, errors_only=False, limit=1, offset=0):
    return conn.execute(
        """
        SELECT id, domain, source, CASE WHEN expired THEN 'failed' ELSE status END AS status,
            started_at, CASE WHEN expired THEN started_at + %s::interval ELSE finished_at END AS finished_at,
            imported, CASE WHEN expired THEN 'interrupted' ELSE error_code END AS error_code,
            CASE WHEN expired THEN %s ELSE error_message END AS error_message
        FROM (SELECT *, status = 'running' AND started_at < now() - %s::interval AS expired
              FROM marketplace_sync_jobs WHERE account_id = %s) AS jobs
        WHERE NOT %s OR status = 'failed' OR expired
        ORDER BY started_at DESC, id DESC LIMIT %s OFFSET %s
        """,
        (
            ACTIVE_JOB_TIMEOUT,
            INTERRUPTED_MESSAGE,
            ACTIVE_JOB_TIMEOUT,
            account_id,
            errors_only,
            limit,
            offset,
        ),
    ).fetchall()


def expire_job(conn, account_id):
    conn.execute(
        """
        UPDATE marketplace_sync_jobs SET status = 'failed', finished_at = now(),
            error_code = 'interrupted', error_message = %s
        WHERE account_id = %s AND status = 'running' AND started_at < now() - %s::interval
        """,
        (INTERRUPTED_MESSAGE, account_id, ACTIVE_JOB_TIMEOUT),
    )


def start_job(pool, account_id, domain, source, full):
    with pool.connection() as conn:
        lock_account(conn, account_id)
        account = connection_for(conn, account_id)
        if not account or not account["active"] or account["mode"] != source:
            raise IntegrationError("source_disabled", "Сначала включите источник данных.")
        expire_job(conn, account_id)
        job_id = uuid4()
        job = conn.execute(
            """
            INSERT INTO marketplace_sync_jobs (id, account_id, domain, source, status)
            VALUES (%s, %s, %s, %s, 'running') ON CONFLICT DO NOTHING RETURNING id
            """,
            (job_id, account_id, domain, source),
        ).fetchone()
        if job is None:
            raise IntegrationError("sync_in_progress", "Дождитесь окончания текущего импорта.")
        cursors = (
            {}
            if full
            else {
                row["domain"]: row["cursor"]
                for row in conn.execute(
                    "SELECT domain, cursor FROM marketplace_sync_cursors WHERE account_id = %s",
                    (account_id,),
                )
            }
        )
        return job_id, cursors


def upsert_products(conn, account_id, products, source):
    result = conn.execute(
        """
        INSERT INTO marketplace_products (account_id, external_id, data, source_updated_at, source)
        SELECT %s, product.external_id, product.data, product.updated_at, %s
        FROM jsonb_to_recordset(%s) AS product(external_id TEXT, data JSONB, updated_at TIMESTAMPTZ)
        ON CONFLICT (account_id, external_id) DO UPDATE SET data = EXCLUDED.data,
            source_updated_at = EXCLUDED.source_updated_at, source = EXCLUDED.source, imported_at = now()
        WHERE marketplace_products.source_updated_at IS NULL
            OR EXCLUDED.source_updated_at >= marketplace_products.source_updated_at
        """,
        (
            account_id,
            source,
            Jsonb(
                [
                    {
                        "external_id": product.external_id,
                        "data": product.model_dump(mode="json"),
                        "updated_at": product.updated_at.isoformat()
                        if product.updated_at
                        else None,
                    }
                    for product in products
                ]
            ),
        ),
    )
    return result.rowcount


def ensure_product_references(conn, account_id, source, product_ids):
    # Orders and traffic reports can reference products absent from a catalog file.
    conn.execute(
        """
        INSERT INTO marketplace_products (account_id, external_id, source)
        SELECT %s, id, %s FROM unnest(%s::text[]) AS id ON CONFLICT DO NOTHING
        """,
        (account_id, source, list(set(product_ids))),
    )


def upsert_orders(conn, account_id, orders, source):
    relational = {
        "external_id",
        "created_at",
        "updated_at",
        "completed_at",
        "status",
        "payment_status",
        "total",
        "refund_amount",
    }
    accepted = {
        row["external_id"]
        for row in conn.execute(
            """
        INSERT INTO marketplace_orders (account_id, external_id, created_at, source_updated_at,
            completed_at, status, payment_status, total, refund_amount, data, source)
        SELECT %s, input.external_id, input.created_at, input.updated_at, input.completed_at,
            input.status, input.payment_status, input.total, input.refund_amount, input.data, %s
        FROM jsonb_to_recordset(%s) AS input(external_id TEXT, created_at TIMESTAMPTZ,
            updated_at TIMESTAMPTZ, completed_at TIMESTAMPTZ, status TEXT, payment_status TEXT,
            total NUMERIC, refund_amount NUMERIC, data JSONB)
        ON CONFLICT (account_id, external_id) DO UPDATE SET created_at = EXCLUDED.created_at,
            source_updated_at = EXCLUDED.source_updated_at, completed_at = EXCLUDED.completed_at,
            status = EXCLUDED.status, payment_status = EXCLUDED.payment_status, total = EXCLUDED.total,
            refund_amount = EXCLUDED.refund_amount, data = EXCLUDED.data, source = EXCLUDED.source,
            imported_at = now()
        WHERE marketplace_orders.source_updated_at IS NULL
            OR EXCLUDED.source_updated_at >= marketplace_orders.source_updated_at
        RETURNING external_id
        """,
            (
                account_id,
                source,
                Jsonb(
                    [
                        order.model_dump(mode="json", include=relational)
                        | {
                            "data": order.model_dump(mode="json", exclude=relational | {"items"}),
                        }
                        for order in orders
                    ]
                ),
            ),
        )
    }
    items = [
        item.model_dump(mode="json") | {"order_id": order.external_id}
        for order in orders
        if order.external_id in accepted
        for item in order.items
    ]
    if items:
        ensure_product_references(conn, account_id, source, (item["product_id"] for item in items))
        conn.execute(
            "DELETE FROM marketplace_order_items WHERE account_id = %s AND order_id = ANY(%s)",
            (account_id, list(accepted)),
        )
        conn.execute(
            """
            INSERT INTO marketplace_order_items (account_id, order_id, external_id, product_id,
                quantity, unit_price, line_total)
            SELECT %s, item.order_id, item.external_id, item.product_id, item.quantity,
                item.unit_price, item.line_total
            FROM jsonb_to_recordset(%s) AS item(order_id TEXT, external_id TEXT, product_id TEXT,
                quantity NUMERIC, unit_price NUMERIC, line_total NUMERIC)
            """,
            (account_id, Jsonb(items)),
        )
    return len(accepted)


def persist(conn, account_id, dataset: Dataset, source):
    if dataset.seller:
        existing = seller_for(conn, account_id)
        if (
            existing
            and existing["external_id"]
            and existing["external_id"] != dataset.seller.external_id
        ):
            raise IntegrationError(
                "seller_mismatch", "Идентификатор продавца отличается от подключённого."
            )
        put_seller(conn, account_id, dataset.seller, source)
    imported = 0
    if dataset.products:
        imported += upsert_products(conn, account_id, dataset.products.records, source)
    if dataset.orders:
        imported += upsert_orders(conn, account_id, dataset.orders.records, source)
    if dataset.views:
        ensure_product_references(
            conn, account_id, source, (row.product_id for row in dataset.views.records)
        )
        imported += conn.execute(
            """
            INSERT INTO marketplace_product_views (account_id, product_id, day, views)
            SELECT %s, input.product_id, input.day, input.views
            FROM jsonb_to_recordset(%s) AS input(product_id TEXT, day DATE, views BIGINT)
            ON CONFLICT (account_id, product_id, day) DO UPDATE SET views = EXCLUDED.views
            """,
            (account_id, Jsonb([row.model_dump(mode="json") for row in dataset.views.records])),
        ).rowcount
    if dataset.promotions:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO marketplace_promotions (account_id, external_id, data, source)
                VALUES (%s, %s, %s, %s) ON CONFLICT (account_id, external_id) DO UPDATE
                SET data = EXCLUDED.data, source = EXCLUDED.source, imported_at = now()
                """,
                [
                    (account_id, promo.external_id, Jsonb(promo.model_dump(mode="json")), source)
                    for promo in dataset.promotions.records
                ],
            )
        imported += len(dataset.promotions.records)
    if dataset.customer_metrics is not None:
        conn.execute(
            "UPDATE connected_marketplaces SET customer_metrics = %s WHERE account_id = %s",
            (Jsonb(dataset.customer_metrics), account_id),
        )
    for domain in ("products", "orders", "promotions"):
        batch = getattr(dataset, domain)
        if batch and batch.checkpoint is not None:
            conn.execute(
                """
                INSERT INTO marketplace_sync_cursors (account_id, domain, cursor) VALUES (%s, %s, %s)
                ON CONFLICT (account_id, domain) DO UPDATE SET cursor = EXCLUDED.cursor
                """,
                (account_id, domain, batch.checkpoint),
            )
    return imported


def finish_job(pool, account_id, job_id, source, dataset):
    with pool.connection() as conn:
        lock_account(conn, account_id)
        job = conn.execute(
            """SELECT status FROM marketplace_sync_jobs WHERE account_id = %s AND id = %s
               AND started_at >= now() - %s::interval""",
            (account_id, job_id, ACTIVE_JOB_TIMEOUT),
        ).fetchone()
        if not job or job["status"] != "running":
            raise IntegrationError(
                "sync_interrupted", "Импорт был прерван. Загрузите файл повторно."
            )
        imported = persist(conn, account_id, dataset, source)
        conn.execute(
            "UPDATE connected_marketplaces SET last_success_at = now() WHERE account_id = %s",
            (account_id,),
        )
        return conn.execute(
            """
            UPDATE marketplace_sync_jobs SET status = 'succeeded', finished_at = now(), imported = %s
            WHERE account_id = %s AND id = %s RETURNING id, domain, status, imported, finished_at
            """,
            (imported, account_id, job_id),
        ).fetchone()


def fail_job(pool, account_id, job_id, error):
    with pool.connection() as conn:
        conn.execute(
            """
            UPDATE marketplace_sync_jobs SET status = 'failed', finished_at = now(),
                error_code = %s, error_message = %s
            WHERE account_id = %s AND id = %s AND status = 'running'
            """,
            (error.code, str(error), account_id, job_id),
        )
    logger.warning("Marketplace import failed (%s)", error.code)


async def run_sync(
    pool: ConnectionPool,
    account_id,
    provider: Provider,
    *,
    domain="all",
    source="file",
    full=False,
    load_dataset=None,
):
    job_id, cursors = await run_in_threadpool(start_job, pool, account_id, domain, source, full)
    try:
        dataset = await load_dataset(cursors) if load_dataset else await sync_all(provider, cursors)
        return await run_in_threadpool(finish_job, pool, account_id, job_id, source, dataset)
    except IntegrationError as error:
        await run_in_threadpool(fail_job, pool, account_id, job_id, error)
        raise
    except Exception:
        # Never pass parser errors, API responses, payload values or SQL parameters to logs.
        error = IntegrationError("sync_failed", "Не удалось сохранить данные. Повторите импорт.")
        await run_in_threadpool(fail_job, pool, account_id, job_id, error)
        raise error from None
