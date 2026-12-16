import hashlib
import json
from datetime import date


def rank(records: dict[str, list[dict]], today: date, excluded: set[str]) -> list[dict]:
    candidates = []
    products = {item["id"]: item for item in records["products"]}
    sales_by_product = {product_id: [] for product_id in products}
    for sale in records["sales"]:
        if sale["product_id"] in sales_by_product:
            sales_by_product[sale["product_id"]].append(sale)

    def add(
        rule,
        kind,
        item,
        score,
        facts,
        title,
        signal,
        priority,
        effect,
        change,
        limit=None,
        input=None,
        metric=None,
    ):
        evidence = json.dumps([rule, item["id"], facts], ensure_ascii=False, sort_keys=True)
        action_id = hashlib.sha256(evidence.encode()).hexdigest()[:24]
        if action_id not in excluded:
            candidates.append(
                {
                    "id": action_id,
                    "rule": rule,
                    "kind": kind,
                    "target_id": item["id"],
                    "title": title,
                    "signal": signal,
                    "priority": priority,
                    "effect": effect,
                    "limit": limit,
                    "change": change,
                    "input": input,
                    "score": score,
                    "summary": {"name": item["name"], "metric": metric},
                }
            )

    for promo in records["promotions"]:
        days = (date.fromisoformat(promo["starts"]) - today).days
        if promo["status"] == "planned" and 0 <= days <= 3:
            add(
                "promotion_due",
                "promotions",
                promo,
                100 - 5 * days,
                [promo["starts"]],
                f"Проверить акцию «{promo['name']}»",
                f"Дата старта — {promo['starts']}. Акция ещё в статусе «Запланирована».",
                f"До запуска дней: {days}. Чем ближе запуск, тем выше приоритет.",
                "Готовность к запуску будет зафиксирована в учёте фермы.",
                "Статус акции изменится на «Готова».",
                "Данных для оценки прироста продаж от акции нет.",
                metric={"kind": "starts_on", "value": promo["starts"]},
            )

    for product in products.values():
        sales = sales_by_product[product["id"]]
        recent = [row for row in sales if 1 <= (today - date.fromisoformat(row["day"])).days <= 7]
        prior = [row for row in sales if 8 <= (today - date.fromisoformat(row["day"])).days <= 14]
        recent_days = len({row["day"] for row in recent})
        prior_days = len({row["day"] for row in prior})
        recorded = sorted(row["day"] for row in recent + prior)
        if min(recent_days, prior_days) < 3:
            add(
                "sparse_sales",
                "products",
                product,
                35,
                recorded,
                f"Дополнить продажи — {product['name']}",
                f"Продажи внесены за {recent_days} дн. в последние 7 дней и за {prior_days} дн. неделей ранее.",
                "Для сравнения нужно минимум три дня с записями в каждом периоде.",
                "В учёте появится ещё одна запись о продаже.",
                "Будет сохранена продажа за вчера для выбранного товара.",
                "Записей пока недостаточно, чтобы оценить динамику или спрогнозировать эффект.",
                "sale",
            )
        else:
            current_units = sum(row["quantity"] for row in recent)
            previous_units = sum(row["quantity"] for row in prior)
            # Unequal observation coverage makes totals unsuitable for a like-for-like comparison.
            change_ratio = (current_units / recent_days) / (previous_units / prior_days)
            if change_ratio <= 0.8:
                drop = round((1 - change_ratio) * 100)
                add(
                    "sales_drop",
                    "products",
                    product,
                    65 + min(drop // 3, 25),
                    [current_units, previous_units, recent_days, prior_days, recorded],
                    f"Разобраться с продажами — {product['name']}",
                    f"По записям: {current_units} шт. за {recent_days} дн. против {previous_units} шт. за {prior_days} дн. Среднее за день с записями ниже на {drop}%.",
                    "Среднее снизилось как минимум на 20%. Большее снижение повышает приоритет.",
                    "Заметка о проверке сохранится в карточке товара.",
                    "В карточку товара добавится ваша заметка о проверке продаж.",
                    "Данные показывают изменение за дни с записями. Причину и будущие продажи по ним определить нельзя.",
                    "note",
                    metric={"kind": "sales_change", "value": -drop},
                )

        if not product["description"].strip():
            add(
                "missing_description",
                "products",
                product,
                60 if product["stock"] else 40,
                [],
                f"Заполнить описание — {product['name']}",
                f"Описание пустое. Остаток — {product['stock']} шт.",
                "Карточки товаров в наличии получают более высокий приоритет.",
                "Покупатели смогут прочитать описание товара.",
                "В карточке товара сохранится введённое описание.",
                "Влияние на конверсию без данных о просмотрах и заказах оценить нельзя.",
                "description",
                metric={"kind": "stock", "value": product["stock"]},
            )

    for segment in records["segments"]:
        if segment["repeat_customers"] > 0 and not segment["follow_up"]:
            add(
                "segment_follow_up",
                "segments",
                segment,
                25,
                [segment["customers"], segment["repeat_customers"]],
                f"Запланировать работу с сегментом «{segment['name']}»",
                f"Повторные покупатели: {segment['repeat_customers']} из {segment['customers']}.",
                "В сегменте есть повторные покупатели и пока нет плана работы.",
                "Следующий шаг будет сохранён в учёте фермы.",
                "В сегменте сохранится ваш план. Сообщения покупателям не отправляются.",
                "Агрегированных данных недостаточно для оценки отклика.",
                "note",
            )

    return sorted(candidates, key=lambda item: (-item["score"], item["id"]))
