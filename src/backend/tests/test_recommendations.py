from datetime import date, timedelta

import pytest

from kapustochka.demo import demo_records
from kapustochka.recommendations import rank

TODAY = date(2026, 12, 16)


def test_urgent_promotion_ranks_above_strong_observed_decline():
    actions = rank(demo_records(TODAY), TODAY, set())

    assert [row["rule"] for row in actions[:3]] == [
        "promotion_due",
        "sales_drop",
        "missing_description",
    ]
    assert "2026-12-17" in actions[0]["signal"]
    assert "60%" in actions[1]["signal"]
    assert actions[0]["score"] > actions[1]["score"]
    assert [row["summary"]["metric"] for row in actions[:3]] == [
        {"kind": "starts_on", "value": "2026-12-17"},
        {"kind": "sales_change", "value": -60},
        {"kind": "stock", "value": 24},
    ]


def test_sparse_history_has_data_gap_without_sales_forecast():
    actions = rank(demo_records(TODAY), TODAY, set())
    cheese = next(row for row in actions if row["target_id"] == "cheese")

    assert cheese["rule"] == "sparse_sales"
    assert "1 дн." in cheese["signal"] and "0 дн." in cheese["signal"]
    assert "недостаточно" in cheese["limit"]
    assert "%" not in cheese["effect"]
    assert cheese["summary"]["metric"] is None


@pytest.mark.parametrize(
    ("days_until_start", "status", "expected_score"),
    [
        (-1, "planned", None),
        (0, "planned", 100),
        (3, "planned", 85),
        (4, "planned", None),
        (0, "ready", None),
    ],
)
def test_promotion_urgency_applies_only_to_planned_promotions_in_window(
    days_until_start, status, expected_score
):
    records = demo_records(TODAY)
    promo = records["promotions"][0]
    promo.update(starts=(TODAY + timedelta(days=days_until_start)).isoformat(), status=status)

    actions = [item for item in rank(records, TODAY, set()) if item["rule"] == "promotion_due"]

    if expected_score is None:
        assert actions == []
    else:
        (action,) = actions
        assert action["score"] == expected_score
        assert promo["starts"] in action["signal"]
        assert str(days_until_start) in action["priority"]


@pytest.mark.parametrize(("last_sale", "expected_score"), [(4, 71), (5, None)])
def test_sales_drop_compares_daily_averages_at_the_twenty_percent_threshold(
    last_sale, expected_score
):
    records = demo_records(TODAY)
    # Recent totals exceed prior totals, but recent sales cover four days instead of three.
    recorded_sales = [(1, 4), (3, 4), (5, 4), (7, last_sale), (8, 5), (10, 5), (14, 5)]
    outside_windows = [(-1, 50), (0, 50), (15, 50)]
    records["sales"] = [
        {"product_id": "honey", "day": (TODAY - timedelta(days=age)).isoformat(), "quantity": units}
        for age, units in recorded_sales + outside_windows
    ]

    actions = [item for item in rank(records, TODAY, set()) if item["target_id"] == "honey"]

    if expected_score is None:
        assert actions == []
    else:
        (action,) = actions
        assert (action["rule"], action["score"]) == ("sales_drop", expected_score)
        assert "16 шт. за 4 дн." in action["signal"]
        assert "15 шт. за 3 дн." in action["signal"]
        assert "20%" in action["signal"]


def test_sparse_history_counts_recorded_dates_even_with_multiple_sales_per_day():
    records = demo_records(TODAY)
    cheese_sale = next(row for row in records["sales"] if row["product_id"] == "cheese")
    recent = [cheese_sale | {"id": f"recent-{index}"} for index in range(3)]
    prior = [
        cheese_sale | {"id": f"prior-{age}", "day": (TODAY - timedelta(days=age)).isoformat()}
        for age in (8, 9, 10)
    ]
    records["sales"] = recent + prior

    (action,) = [item for item in rank(records, TODAY, set()) if item["target_id"] == "cheese"]

    assert action["rule"] == "sparse_sales"
    assert "1 дн." in action["signal"] and "3 дн." in action["signal"]
    assert "спрогнозировать" in action["limit"]
