from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from random import Random
from typing import Literal
from uuid import UUID

from pydantic import Field

from .demo import demo_records
from .integrations.svoe_rodnoe.provider import Order, OrderItem, Product, Promotion, Record, Seller
from .models import Segment


class DemoSnapshot(Record):
    synthetic: Literal[True]
    seller: Seller
    products: list[Product] = Field(max_length=100)
    orders: list[Order] = Field(max_length=500)
    promotions: list[Promotion] = Field(max_length=30)
    segments: list[Segment] = Field(max_length=10)


def generate_snapshot(account_id: UUID, today: date) -> DemoSnapshot:
    rng = Random(account_id.int)
    baseline = demo_records(today)
    farm, region = rng.choice(
        [
            ("Луговая", "Тульская область"),
            ("Берёзовая", "Калужская область"),
            ("Речная", "Тверская область"),
            ("Солнечная", "Ярославская область"),
        ]
    )

    def timestamp(day: date) -> datetime:
        return datetime.combine(day, time(10), tzinfo=UTC)

    registered = timestamp(today)
    products = [
        Product(
            external_id=item["id"],
            name=item["name"],
            category={"honey": "Мёд", "eggs": "Яйца", "cheese": "Молочная продукция"}[item["id"]],
            description=item["description"],
            price=item["price"] + rng.randrange(-4, 5) * 10,
            stock=item["stock"] + rng.randint(-8, 12),
            available=True,
            publication_status="published",
            created_at=registered - timedelta(days=rng.randint(35, 90)),
            updated_at=registered,
        )
        for item in baseline["products"]
    ]
    catalog = {item.external_id: item for item in products}
    orders = []
    buyers = Counter()

    def add_order(product, created, quantity, status, payment):
        amount = product.price * quantity
        completed = created + timedelta(hours=4) if status == "completed" else None
        cancelled = created + timedelta(hours=1) if status == "cancelled" else None
        refunded = completed + timedelta(hours=3) if payment == "refunded" else None
        orders.append(
            Order(
                external_id=f"demo-order-{len(orders) + 1:03}",
                status=status,
                payment_status=payment,
                created_at=created,
                updated_at=refunded or completed or cancelled or created,
                completed_at=completed,
                cancelled_at=cancelled,
                refunded_at=refunded,
                total=amount,
                refund_amount=amount if refunded else None,
                items=[
                    OrderItem(
                        external_id="1",
                        product_id=product.external_id,
                        quantity=quantity,
                        unit_price=product.price,
                        line_total=amount,
                    )
                ],
            )
        )
        if completed and payment == "paid":
            buyers[rng.randrange(4)] += 1

    for sale in baseline["sales"]:
        product = catalog[sale["product_id"]]
        created = timestamp(date.fromisoformat(sale["day"]))
        # Small variations preserve the intended drop between the two sales windows.
        add_order(product, created, sale["quantity"] + rng.randint(-1, 1), "completed", "paid")
    for status, payment in [
        ("pending", "unpaid"),
        ("processing", "paid"),
        ("cancelled", "unpaid"),
        ("completed", "refunded"),
    ] * rng.randint(2, 4):
        add_order(
            rng.choice(products),
            registered - timedelta(days=rng.randint(1, 14)),
            rng.randint(1, 5),
            status,
            payment,
        )

    promo = baseline["promotions"][0]
    return DemoSnapshot(
        synthetic=True,
        seller=Seller(
            external_id=f"demo-{account_id}",
            farm_name=f"Демо-ферма «{farm}»",
            region=region,
            delivery_methods=["Самовывоз", "Курьер"],
            status="demo",
        ),
        products=products,
        orders=orders,
        promotions=[
            Promotion(
                external_id=promo["id"],
                name=promo["name"],
                discount_percent=rng.randint(5, 15),
                starts_at=timestamp(date.fromisoformat(promo["starts"])),
                ends_at=timestamp(date.fromisoformat(promo["ends"])),
                active=False,
                product_ids=[promo["product_id"]],
            )
        ],
        segments=[
            Segment(
                name="Покупатели демо-фермы",
                customers=len(buyers),
                repeat_customers=sum(count > 1 for count in buyers.values()),
            )
        ],
    )
