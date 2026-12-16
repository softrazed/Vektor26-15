import asyncio
import logging
import os
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo

import httpx
from httpx import Client
from psycopg import Error
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout
from pydantic import ValidationError

from .demo_marketplace import DemoSnapshot
from .models import MODELS
from .storage import insert_record, lock_account

logger = logging.getLogger(__name__)


def import_snapshot(conn, account_id, snapshot: DemoSnapshot, timezone: ZoneInfo):
    sales = [
        order
        for order in snapshot.orders
        if order.status == "completed"
        and order.payment_status == "paid"
        and order.completed_at is not None
    ]
    records = {
        "products": [
            (
                product.external_id,
                {
                    "name": product.name,
                    "description": product.description or "",
                    "stock": product.stock,
                    "price": product.price,
                },
            )
            for product in snapshot.products
        ],
        "sales": [
            (
                f"{order.external_id}-{item.external_id}",
                {
                    "product_id": item.product_id,
                    "day": order.completed_at.astimezone(timezone).date(),
                    "quantity": item.quantity,
                    "revenue": item.line_total,
                },
            )
            for order in sales
            for item in order.items
        ],
        "promotions": [
            (
                promotion.external_id,
                {
                    "name": promotion.name,
                    "product_id": promotion.product_ids[0],
                    "starts": promotion.starts_at.astimezone(timezone).date(),
                    "ends": promotion.ends_at.astimezone(timezone).date(),
                    "status": "planned",
                },
            )
            for promotion in snapshot.promotions
        ],
        "segments": [
            (f"demo-segment-{index}", segment.model_dump())
            for index, segment in enumerate(snapshot.segments, 1)
        ],
    }
    lock_account(conn, account_id)
    for kind, entries in records.items():
        for record_id, data in entries:
            record = MODELS[kind].model_validate(data).model_dump(mode="json")
            insert_record(conn, account_id, kind, record, record_id)
    return {
        "farm_name": snapshot.seller.farm_name,
        "product_count": len(snapshot.products),
        "order_count": len(snapshot.orders),
        "sales_count": len(sales),
        "sales_total": str(sum(order.total - (order.refund_amount or 0) for order in sales)),
        "promotion_count": len(snapshot.promotions),
    }


def process_next(pool, client: httpx.Client, timezone: ZoneInfo) -> bool:
    with pool.connection() as conn:
        job = conn.execute("""
            SELECT i.account_id, i.registered_on, a.demo FROM demo_marketplace_imports i
            JOIN farm_accounts a ON a.id = i.account_id
            WHERE i.imported_at IS NULL AND i.next_attempt_at <= now()
            ORDER BY i.next_attempt_at, i.account_id LIMIT 1 FOR UPDATE OF i SKIP LOCKED
        """).fetchone()
        if job is None:
            return False
        account_id = job["account_id"]
        route = f"/v1/farms/{account_id}"
        try:
            client.put(
                route, json={"registered_on": job["registered_on"].isoformat()}
            ).raise_for_status()
            summary = None
            if job["demo"]:
                payload = client.get(route).raise_for_status().content
                snapshot = DemoSnapshot.model_validate_json(payload)
                with conn.transaction():
                    summary = import_snapshot(conn, account_id, snapshot, timezone)
        except httpx.HTTPError, ValidationError, Error:
            logger.warning("Demo marketplace delivery will retry")
            conn.execute(
                """
                UPDATE demo_marketplace_imports SET attempts = attempts + 1,
                    next_attempt_at = now() + interval '5 seconds' WHERE account_id = %s
            """,
                (account_id,),
            )
        else:
            conn.execute(
                """
                UPDATE demo_marketplace_imports SET imported_at = now(), summary = %s WHERE account_id = %s
            """,
                (Jsonb(summary) if summary is not None else None, account_id),
            )
        return True


@asynccontextmanager
async def demo_import_worker(pool, timezone: ZoneInfo):
    base_url = os.getenv("DEMO_MARKETPLACE_URL", "").strip()
    token = os.getenv("DEMO_MARKETPLACE_TOKEN", "")
    if not base_url or len(token) < 32:
        yield False
        return

    async def work(stop: asyncio.Event, client: httpx.Client):
        while not stop.is_set():
            try:
                if await asyncio.to_thread(process_next, pool, client, timezone):
                    continue
            except Error, PoolTimeout:
                logger.warning("Demo marketplace queue temporarily unavailable")
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass

    with Client(
        base_url=base_url,
        timeout=3.0,
        trust_env=False,
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        stop = asyncio.Event()
        task = asyncio.create_task(work(stop, client))
        try:
            yield True
        finally:
            stop.set()
            await task


def import_status(conn, account_id):
    job = conn.execute(
        """
        SELECT imported_at, summary, attempts FROM demo_marketplace_imports WHERE account_id = %s
    """,
        (account_id,),
    ).fetchone()
    if not job:
        return {"status": "unavailable"}
    if not job["imported_at"]:
        return {"status": "retrying" if job["attempts"] else "pending"}
    return {"status": "imported", "imported_at": job["imported_at"], "summary": job["summary"]}
