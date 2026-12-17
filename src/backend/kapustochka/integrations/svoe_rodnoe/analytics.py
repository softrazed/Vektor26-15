from decimal import Decimal


def counts_for(conn, account_id):
    return conn.execute(
        """
        SELECT (SELECT count(*) FROM marketplace_products WHERE account_id = %s AND data IS NOT NULL) AS products,
               (SELECT count(*) FROM marketplace_orders WHERE account_id = %s) AS orders,
               (SELECT count(*) FROM marketplace_promotions WHERE account_id = %s) AS promotions
        """,
        (account_id, account_id, account_id),
    ).fetchone()


def list_products(conn, account_id, limit, offset):
    return [
        row["data"] | {"source": row["source"], "imported_at": row["imported_at"]}
        for row in conn.execute(
            """
        SELECT data, source, imported_at FROM marketplace_products WHERE account_id = %s AND data IS NOT NULL
        ORDER BY external_id LIMIT %s OFFSET %s
        """,
            (account_id, limit, offset),
        )
    ]


def list_orders(conn, account_id, limit, offset):
    results = []
    for row in conn.execute(
        """
        SELECT o.external_id, o.created_at, o.source_updated_at AS updated_at, o.completed_at,
            o.status, o.payment_status, o.total::text, o.refund_amount::text, o.data, o.source, o.imported_at,
            (SELECT jsonb_agg(jsonb_build_object('external_id', i.external_id,
                    'product_id', i.product_id, 'quantity', i.quantity::text,
                    'unit_price', i.unit_price::text, 'line_total', i.line_total::text) ORDER BY i.external_id)
             FROM marketplace_order_items i WHERE i.account_id = o.account_id AND i.order_id = o.external_id) AS items
        FROM marketplace_orders o WHERE o.account_id = %s
        ORDER BY o.created_at DESC, o.external_id DESC LIMIT %s OFFSET %s
        """,
        (account_id, limit, offset),
    ):
        results.append(row.pop("data") | row)
    return results


# A paid order awaiting fulfillment has cash movement, but contributes no completed sales here.
ORDER_NET = """
    SELECT *, CASE WHEN status <> 'completed' THEN NULL
        WHEN payment_status = 'paid' THEN total - coalesce(refund_amount, 0)
        WHEN payment_status = 'partially_refunded' AND refund_amount IS NOT NULL
            AND refund_amount < total THEN total - refund_amount
    END AS recognized_amount
    FROM marketplace_orders WHERE account_id = %s
"""


def metrics_for(conn, account_id, timezone, *, detail_limit=100):
    summary = conn.execute(
        f"""
        WITH orders AS ({ORDER_NET})
        SELECT count(*) AS orders,
            count(*) FILTER (WHERE status = 'pending') AS pending_orders,
            count(*) FILTER (WHERE status = 'processing') AS processing_orders,
            count(*) FILTER (WHERE status = 'completed') AS completed_orders,
            count(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
            count(*) FILTER (WHERE status = 'unknown') AS unknown_status_orders,
            count(*) FILTER (WHERE payment_status = 'paid') AS paid_orders,
            count(*) FILTER (WHERE payment_status = 'refunded') AS refunded_orders,
            count(*) FILTER (WHERE payment_status = 'partially_refunded') AS partially_refunded_orders,
            count(recognized_amount) AS recognized_orders,
            count(*) FILTER (WHERE status = 'completed' AND recognized_amount IS NULL
                AND payment_status <> 'refunded') AS unmeasured_completed_orders,
            count(*) FILTER (WHERE recognized_amount IS NOT NULL
                AND completed_at IS NULL) AS undated_recognized_orders,
            sum(recognized_amount)::text AS recognized_revenue,
            round(avg(recognized_amount), 2)::text AS average_order_value
        FROM orders
        """,
        (account_id,),
    ).fetchone()
    known_orders = summary["orders"] - summary["unknown_status_orders"]
    summary["cancellation_rate"] = (
        str((Decimal(summary["cancelled_orders"]) / known_orders).quantize(Decimal("0.0001")))
        if known_orders
        else None
    )
    trend = conn.execute(
        f"""
        WITH orders AS ({ORDER_NET})
        SELECT (completed_at AT TIME ZONE %s)::date AS day, count(*) AS orders,
            sum(recognized_amount)::text AS recognized_revenue
        FROM orders WHERE recognized_amount IS NOT NULL AND completed_at IS NOT NULL
        GROUP BY day ORDER BY day DESC LIMIT %s
        """,
        (account_id, timezone, detail_limit),
    ).fetchall()
    products = conn.execute(
        f"""
        WITH orders AS ({ORDER_NET})
        SELECT i.product_id, p.data->>'name' AS name, sum(i.quantity)::text AS units_before_returns,
            sum(i.line_total) FILTER (WHERE o.payment_status = 'paid'
                AND coalesce(o.refund_amount, 0) = 0)::text AS reported_line_revenue,
            count(*) FILTER (WHERE i.line_total IS NULL OR o.payment_status <> 'paid'
                OR coalesce(o.refund_amount, 0) > 0) AS lines_without_attributed_revenue
        FROM orders o JOIN marketplace_order_items i ON i.account_id = o.account_id AND i.order_id = o.external_id
        JOIN marketplace_products p ON p.account_id = i.account_id AND p.external_id = i.product_id
        WHERE o.recognized_amount IS NOT NULL
        GROUP BY i.product_id, p.data->>'name' ORDER BY sum(i.quantity) DESC, i.product_id LIMIT %s
        """,
        (account_id, detail_limit),
    ).fetchall()
    return {
        "currency": "RUB",
        "summary": summary,
        "sales_by_day": trend,
        "product_ranking": products,
    }


def recommendation_metrics(conn, account_id, timezone):
    connection = conn.execute(
        "SELECT last_success_at, mode FROM connected_marketplaces WHERE account_id = %s",
        (account_id,),
    ).fetchone()
    if not connection or connection["last_success_at"] is None:
        return None
    views = conn.execute(
        """
        SELECT sum(views) AS views, min(day) AS first_day, max(day) AS last_day,
            count(DISTINCT day) AS days_with_data
        FROM marketplace_product_views WHERE account_id = %s
        """,
        (account_id,),
    ).fetchone()
    return {
        "source": "svoe_rodnoe",
        "acquisition": connection["mode"],
        "last_success_at": connection["last_success_at"].isoformat(),
        "counts": counts_for(conn, account_id),
        "product_views": views if views["days_with_data"] else None,
        **metrics_for(conn, account_id, timezone, detail_limit=14),
    }
