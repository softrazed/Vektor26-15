from datetime import date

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


def test_sparse_history_has_data_gap_without_sales_forecast():
    actions = rank(demo_records(TODAY), TODAY, set())
    cheese = next(row for row in actions if row["target_id"] == "cheese")

    assert cheese["rule"] == "sparse_sales"
    assert "1 дн." in cheese["signal"] and "0 дн." in cheese["signal"]
    assert "недостаточно" in cheese["limit"]
    assert "%" not in cheese["effect"]
