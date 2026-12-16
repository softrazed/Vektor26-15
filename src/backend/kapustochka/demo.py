from datetime import date, timedelta


def demo_records(today: date) -> dict[str, list[dict]]:
    def day(offset: int) -> str:
        return (today + timedelta(days=offset)).isoformat()

    sales = []
    for index, (offset, units) in enumerate(
        [(-14, 12), (-12, 14), (-9, 14), (-7, 5), (-5, 6), (-2, 5)]
    ):
        sales.append(
            {
                "id": f"honey-sale-{index}",
                "product_id": "honey",
                "day": day(offset),
                "quantity": units,
                "revenue": units * 550,
            }
        )
    sales.append(
        {
            "id": "cheese-sale",
            "product_id": "cheese",
            "day": day(-2),
            "quantity": 3,
            "revenue": 1170,
        }
    )
    return {
        "products": [
            {
                "id": "honey",
                "name": "Мёд цветочный",
                "description": "Цветочный мёд, банка 500 г.",
                "price": 550,
                "stock": 34,
            },
            {"id": "eggs", "name": "Яйца фермерские", "description": "", "price": 180, "stock": 24},
            {
                "id": "cheese",
                "name": "Сыр молодой",
                "description": "Мягкий сыр, упаковка 200 г.",
                "price": 390,
                "stock": 18,
            },
        ],
        "sales": sales,
        "promotions": [
            {
                "id": "weekend",
                "name": "Фермерская неделя",
                "product_id": "honey",
                "starts": day(1),
                "ends": day(5),
                "status": "planned",
            }
        ],
        "segments": [
            {
                "id": "regulars",
                "name": "Постоянные покупатели",
                "customers": 32,
                "repeat_customers": 21,
                "follow_up": "",
            }
        ],
    }
