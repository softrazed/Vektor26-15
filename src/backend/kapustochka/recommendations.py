import hashlib
import json
from datetime import date, timedelta


def rank(
    records: dict[str, list[dict]], today: date, excluded: set[str], *, coverage=None, demo=True
) -> list[dict]:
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
                [promo["starts"], promo["ends"], promo["name"], promo["product_id"]],
                f"Проверить акцию «{promo['name']}»",
                f"Дата старта — {promo['starts']}. Акция ещё в статусе «Запланирована».",
                f"До запуска дней: {days}. Чем ближе запуск, тем выше приоритет.",
                "Готовность к запуску будет зафиксирована в учёте фермы.",
                "Статус акции изменится на «Готова» в этом кабинете.",
                "Данных для оценки прироста продаж от акции нет.",
                metric={"kind": "starts_on", "value": promo["starts"]},
            )

    for product in products.values():
        imported = product.get("source") == "marketplace"
        if product.get("catalog_missing") or product.get("publication_status") == "archived":
            continue
        sales = sales_by_product[product["id"]]
        recent = [row for row in sales if 1 <= (today - date.fromisoformat(row["day"])).days <= 7]
        prior = [row for row in sales if 8 <= (today - date.fromisoformat(row["day"])).days <= 14]
        recent_days = len({row["day"] for row in recent})
        prior_days = len({row["day"] for row in prior})
        recorded = sorted(row["day"] for row in recent + prior)
        complete_windows = (
            bool(
                coverage
                and coverage["starts"] <= today - timedelta(days=14)
                and coverage["ends"] >= today - timedelta(days=1)
            )
            if imported
            else recent_days == prior_days == 7
        )
        if demo and not imported and min(recent_days, prior_days) < 3:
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
        elif complete_windows or (demo and not imported):
            current_units = sum(row["quantity"] for row in recent)
            previous_units = sum(row["quantity"] for row in prior)
            change_ratio = (
                (
                    current_units / previous_units
                    if complete_windows
                    else (current_units / recent_days) / (previous_units / prior_days)
                )
                if previous_units
                else 1
            )
            if change_ratio <= 0.8:
                drop = round((1 - change_ratio) * 100)
                signal = (
                    f"За последние 7 полных дней: {current_units:g} ед., неделей ранее: "
                    f"{previous_units:g} ед. Снижение — {drop}%."
                    if complete_windows
                    else f"По записям: {current_units} шт. за {recent_days} дн. против {previous_units} шт. за {prior_days} дн. Среднее за день с записями ниже на {drop}%."
                )
                add(
                    "sales_drop",
                    "products",
                    product,
                    65 + min(drop // 3, 25),
                    [
                        str(current_units),
                        str(previous_units),
                        recent_days,
                        prior_days,
                        recorded,
                        complete_windows,
                    ],
                    f"Разобраться с продажами — {product['name']}",
                    signal,
                    "Продажи снизились как минимум на 20%. Большее снижение повышает приоритет.",
                    "Сохранится следующий шаг по итогам разбора.",
                    "В карточку товара добавится ваша заметка о проверке продаж.",
                    "По продажам виден масштаб снижения. Уточните наличие, цену и просмотры в аналитике. Причина и будущие продажи пока неизвестны.",
                    "note",
                    metric={"kind": "sales_change", "value": -drop},
                )

        stock = product["stock"]
        if not product["description"].strip() and not product.get("description_draft"):
            add(
                "missing_description",
                "products",
                product,
                60 if stock else 40,
                [product["name"], str(stock)],
                f"Заполнить описание — {product['name']}",
                f"Описание пустое. Остаток — {stock:g} ед."
                if stock is not None
                else "Описание пустое. Остаток неизвестен.",
                "Карточки товаров в наличии получают более высокий приоритет.",
                "Будет готов текст для карточки товара на витрине.",
                "Текст сохранится в этом кабинете. Его можно перенести на витрину вручную.",
                "Влияние на конверсию без данных о просмотрах и заказах оценить нельзя.",
                "description",
                metric={"kind": "stock", "value": stock} if stock is not None else None,
            )

        threshold = product.get("stock_threshold")
        if stock is not None and threshold is not None and stock <= threshold:
            source_day = product.get("source_day")
            if imported and (
                not source_day or date.fromisoformat(source_day) < today - timedelta(days=3)
            ):
                continue
            add(
                "low_stock",
                "products",
                product,
                82 if stock == 0 else 72,
                [str(stock), str(threshold), product.get("source_day")],
                f"Проверить остаток — {product['name']}",
                f"Остаток — {stock:g} ед., установленный порог — {threshold:g} ед.",
                "Остаток достиг порога пополнения.",
                "Вы сохраните план пополнения или решение о паузе.",
                "План сохранится в кабинете. Остаток и доступность на площадке не изменятся.",
                "Сигнал срабатывает по указанному порогу. Дату дефицита по нему оценить нельзя.",
                "note",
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
