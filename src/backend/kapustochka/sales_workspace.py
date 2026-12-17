from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256

from .integrations.svoe_rodnoe.analytics import ORDER_NET
from .storage import records_for

ACCOUNT_ORDER_NET = ORDER_NET.replace("%s", "%(account)s")


def imported_id(external_id):
    return "market-" + sha256(external_id.encode()).hexdigest()[:32]


def marketplace_products(conn, account_id):
    products = {}
    for row in conn.execute(
        """
        SELECT external_id, data, source_updated_at FROM marketplace_products WHERE account_id = %s
        """,
        (account_id,),
    ):
        external_id = row["external_id"]
        data = row["data"] or {}
        record_id = imported_id(external_id)
        products[record_id] = {
            "id": record_id,
            "external_id": external_id,
            "name": data.get("name", external_id),
            "description": data.get("description") or "",
            "price": numeric(data.get("price")),
            "discounted_price": numeric(data.get("discounted_price")),
            "stock": numeric(data.get("stock")),
            "publication_status": data.get("publication_status"),
            "category": data.get("category"),
            "source": "marketplace",
            "source_day": row["source_updated_at"].date().isoformat()
            if row["source_updated_at"]
            else None,
            "catalog_missing": not data,
        }
    return products


def numeric(value):
    return Decimal(str(value)) if value is not None else None


def planning_for(conn, account_id):
    return {
        row.pop("product_id"): {key: value for key, value in row.items() if value is not None}
        for row in conn.execute(
            """
            SELECT product_id, unit_cost, stock_threshold, description_draft, sales_review, stock_plan
            FROM product_planning WHERE account_id = %s
            """,
            (account_id,),
        )
    }


def sales_coverage(conn, account_id):
    return conn.execute(
        "SELECT starts, ends FROM marketplace_sales_coverage WHERE account_id = %s",
        (account_id,),
    ).fetchone()


def incomplete_orders(conn, account_id, zone, start, end):
    return conn.execute(
        """
        SELECT count(*) AS total FROM marketplace_orders
        WHERE account_id = %s
          AND (coalesce(completed_at, created_at) AT TIME ZONE %s)::date BETWEEN %s AND %s
          AND (status = 'unknown' OR (status = 'completed' AND (
            payment_status = 'unknown' OR (payment_status IN ('paid', 'partially_refunded')
              AND (completed_at IS NULL OR (payment_status = 'partially_refunded' AND refund_amount IS NULL)))
          )))
        """,
        (account_id, zone, start, end),
    ).fetchone()["total"]


def marketplace_sales(conn, account_id, zone, *, start=None, end=None):
    return [
        row
        | {
            "id": imported_id(f"{len(row['order_id'])}:{row['order_id']}:{row['line_id']}"),
            "product_id": imported_id(row["product_id"]),
        }
        for row in conn.execute(
            f"""
            WITH orders AS ({ACCOUNT_ORDER_NET})
            SELECT o.external_id AS order_id, i.external_id AS line_id,
                   i.product_id, (o.completed_at AT TIME ZONE %(zone)s)::date::text AS day,
                   i.quantity, CASE WHEN o.payment_status = 'paid'
                     AND coalesce(o.refund_amount, 0) = 0 THEN i.line_total END AS revenue,
                   'marketplace' AS source
            FROM orders o JOIN marketplace_order_items i
                ON i.account_id = o.account_id AND i.order_id = o.external_id
            WHERE o.recognized_amount IS NOT NULL AND o.completed_at IS NOT NULL
              AND (%(start)s::date IS NULL OR (o.completed_at AT TIME ZONE %(zone)s)::date >= %(start)s)
              AND (%(end)s::date IS NULL OR (o.completed_at AT TIME ZONE %(zone)s)::date <= %(end)s)
            """,
            {"account": account_id, "zone": zone, "start": start, "end": end},
        )
    ]


def workspace_records(conn, account_id, zone, *, since=None):
    records = records_for(conn, account_id)
    planning = planning_for(conn, account_id)
    products = marketplace_products(conn, account_id)
    records["products"].extend(products.values())
    for product in records["products"]:
        product.update(planning.get(product["id"], {}))
    records["sales"].extend(marketplace_sales(conn, account_id, zone, start=since))
    return records


def marketplace_activity(conn, account_id, zone, start, end):
    return conn.execute(
        f"""
        WITH orders AS ({ACCOUNT_ORDER_NET}), dated AS (
            SELECT *, (completed_at AT TIME ZONE %(zone)s)::date AS day
            FROM orders
        )
        SELECT day::text, count(*) AS orders, sum(recognized_amount) AS revenue
        FROM dated
        WHERE recognized_amount IS NOT NULL AND day BETWEEN %(start)s AND %(end)s
        GROUP BY day
        """,
        {"account": account_id, "zone": zone, "start": start, "end": end},
    ).fetchall()


def overview(conn, account_id, zone, start, end, requested_source, demo, product_id=None):
    marketplace = marketplace_products(conn, account_id)
    has_orders = conn.execute(
        "SELECT EXISTS(SELECT 1 FROM marketplace_orders WHERE account_id = %s) AS present",
        (account_id,),
    ).fetchone()["present"]
    has_views = conn.execute(
        "SELECT EXISTS(SELECT 1 FROM marketplace_product_views WHERE account_id = %s) AS present",
        (account_id,),
    ).fetchone()["present"]
    has_marketplace = bool(marketplace or has_orders or has_views)
    source = requested_source or ("marketplace" if has_marketplace else "farm")
    planning = planning_for(conn, account_id)
    declared_coverage = sales_coverage(conn, account_id) if source == "marketplace" else None
    order_gaps = (
        incomplete_orders(conn, account_id, zone, start, end) if source == "marketplace" else 0
    )
    coverage = declared_coverage if not order_gaps else None
    local = records_for(conn, account_id) if source == "farm" else None
    catalog = (
        marketplace if source == "marketplace" else {row["id"]: row for row in local["products"]}
    )
    sales = (
        marketplace_sales(conn, account_id, zone, start=start, end=end)
        if source == "marketplace"
        else [row for row in local["sales"] if start.isoformat() <= row["day"] <= end.isoformat()]
    )

    series = {}
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        complete = bool(coverage and coverage["starts"] <= day <= coverage["ends"])
        series[day.isoformat()] = {
            "day": day.isoformat(),
            "units": Decimal(0) if complete else None,
            "revenue": Decimal(0) if complete else None,
            "orders": 0 if complete else None,
            "views": None,
        }
    product_series = {key: day.copy() for key, day in series.items()} if product_id else {}
    product_orders = defaultdict(set)
    focused_orders = defaultdict(set)
    incomplete_focused_revenue = set()

    products = {}
    for record_id, row in catalog.items():
        plan = planning.get(record_id, {})
        price = numeric(row.get("discounted_price"))
        if price is None:
            price = numeric(row.get("price"))
        products[record_id] = {
            "id": record_id,
            "name": row["name"],
            "units": None,
            "revenue": None,
            "revenue_incomplete": False,
            "views": None,
            "view_days": 0,
            "orders_per_100_views": None,
            "stock": row.get("stock"),
            "unit_cost": plan.get("unit_cost"),
            "stock_threshold": plan.get("stock_threshold"),
            "unit_contribution": (
                price - plan["unit_cost"] if price is not None and "unit_cost" in plan else None
            ),
        }

    for sale in sales:
        day = series[sale["day"]]
        day["units"] = (day["units"] or Decimal(0)) + numeric(sale["quantity"])
        product = products.get(sale["product_id"])
        revenue = numeric(sale["revenue"])
        if source == "farm":
            day["revenue"] = (day["revenue"] or Decimal(0)) + revenue
        if product is not None:
            product["units"] = (product["units"] or Decimal(0)) + numeric(sale["quantity"])
            if revenue is None:
                product["revenue_incomplete"] = True
            else:
                product["revenue"] = (product["revenue"] or Decimal(0)) + revenue
        if source == "marketplace":
            product_orders[sale["product_id"]].add(sale["order_id"])
        if sale["product_id"] == product_id:
            focused = product_series[sale["day"]]
            focused["units"] = (focused["units"] or Decimal(0)) + numeric(sale["quantity"])
            if revenue is None:
                incomplete_focused_revenue.add(sale["day"])
            else:
                focused["revenue"] = (focused["revenue"] or Decimal(0)) + revenue
            if source == "marketplace":
                focused_orders[sale["day"]].add(sale["order_id"])

    for day, orders in focused_orders.items():
        product_series[day]["orders"] = len(orders)
    for day in incomplete_focused_revenue:
        product_series[day]["revenue"] = None

    if source == "marketplace":
        for row in marketplace_activity(conn, account_id, zone, start, end):
            series[row["day"]].update(row)
        view_rows = conn.execute(
            """
            SELECT product_id, day::text, views FROM marketplace_product_views
            WHERE account_id = %s AND day BETWEEN %s AND %s
            """,
            (account_id, start, end),
        )
        for row in view_rows:
            record_id = imported_id(row["product_id"])
            if record_id not in products:
                products[record_id] = {
                    "id": record_id,
                    "name": row["product_id"],
                    "units": None,
                    "revenue": None,
                    "revenue_incomplete": False,
                    "views": None,
                    "view_days": 0,
                    "stock": None,
                    "orders_per_100_views": None,
                    "unit_cost": None,
                    "stock_threshold": None,
                    "unit_contribution": None,
                }
            add_views(series[row["day"]], products[record_id], row["views"])
            if record_id == product_id:
                product_series[row["day"]]["views"] = row["views"]
    elif demo and local["sales"]:
        sale_days = [row["day"] for row in local["sales"]]
        first, last = min(sale_days), max(sale_days)
        for day in series.values():
            if first <= day["day"] <= last:
                for product in products.values():
                    digest = sha256(f"{product['id']}:{day['day']}".encode()).digest()
                    views = 12 + digest[0] % 54
                    add_views(day, product, views)
                    if product["id"] == product_id:
                        product_series[day["day"]]["views"] = views

    if coverage and coverage["starts"] <= start and coverage["ends"] >= end:
        for record_id, product in products.items():
            if product["views"] and product["view_days"] == len(series):
                product["orders_per_100_views"] = round(
                    Decimal(len(product_orders[record_id]) * 100) / product["views"], 2
                )

    totals = {}
    for metric in ("units", "revenue", "orders", "views"):
        values = [day[metric] for day in series.values() if day[metric] is not None]
        totals[metric] = sum(values) if values else None
    totals["average_order"] = (
        round(totals["revenue"] / totals["orders"], 2) if totals["orders"] else None
    )
    previous = None
    duration = (end - start).days + 1
    if coverage and start.toordinal() > duration:
        previous_start, previous_end = start - timedelta(days=duration), start - timedelta(days=1)
        if (
            coverage["starts"] <= previous_start
            and coverage["ends"] >= end
            and not incomplete_orders(conn, account_id, zone, previous_start, previous_end)
        ):
            days = marketplace_activity(conn, account_id, zone, previous_start, previous_end)
            previous = {
                "start": previous_start,
                "end": previous_end,
                "revenue": sum(row["revenue"] for row in days),
                "orders": sum(row["orders"] for row in days),
            }
    return {
        "source": source,
        "sources": ["farm", "marketplace"]
        if has_marketplace or source == "marketplace"
        else ["farm"],
        "synthetic": bool(demo and source == "farm"),
        "start": start,
        "end": end,
        "coverage": declared_coverage,
        "order_gaps": order_gaps,
        "view_days": sum(day["views"] is not None for day in series.values()),
        "summary": totals,
        "previous": previous,
        "series": list(series.values()),
        "product_series": list(product_series.values()) if product_id in products else None,
        "products": sorted(
            products.values(), key=lambda row: (-(row["revenue"] or 0), row["name"])
        ),
    }


def add_views(day, product, views):
    day["views"] = (day["views"] or 0) + views
    product["views"] = (product["views"] or 0) + views
    product["view_days"] += 1
