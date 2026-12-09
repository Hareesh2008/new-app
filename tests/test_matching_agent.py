"""Unit tests for MatchingAgent weighted scoring formula and ranking."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.agents.matching_agent import MatchingAgent, confidence_label_for_score, score_category


def test_weighted_formula_exact_calculation() -> None:
    """Weighted score equals 0.35*Image + 0.25*Desc + 0.20*Loc + 0.10*Time + 0.10*Cat."""
    agent = MatchingAgent(threshold=0.60)
    t0 = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)

    lost_wallet = {
        "id": 1,
        "report_type": "lost",
        "name": "Black leather wallet",
        "category": "wallet",
        "description": "Black bifold wallet lost near library study hall",
        "colour": "black",
        "brand": "Fossil",
        "location": "library",
        "event_time": t0,
        "image_features": None,
    }
    found_wallet = {
        "id": 2,
        "report_type": "found",
        "name": "Black purse",
        "category": "wallet",
        "description": "Black leather wallet found at library entrance",
        "colour": "black",
        "brand": "Fossil",
        "location": "library",
        "event_time": t0 + timedelta(hours=1),
        "image_features": None,
    }
    found_keys = {
        "id": 3,
        "report_type": "found",
        "name": "Silver hostel keys",
        "category": "keys",
        "description": "Set of three silver keys near parking lot",
        "colour": "silver",
        "brand": "",
        "location": "parking",
        "event_time": t0 + timedelta(hours=40),
        "image_features": None,
    }

    res = agent.run(anchor_item=lost_wallet, candidates=[found_keys, found_wallet])
    matches = res.data["matches"]
    assert len(matches) == 1
    top = matches[0]
    assert top["found_item_id"] == 2
    assert top["is_possible_match"] is True

    expected = round(
        0.35 * top["image_score"]
        + 0.25 * top["description_score"]
        + 0.20 * top["location_score"]
        + 0.10 * top["time_score"]
        + 0.10 * top["category_score"],
        4,
    )
    assert abs(top["total_score"] - expected) < 1e-4
    assert len(top["reasons"]) == 5


def test_category_scoring_and_confidence_labels() -> None:
    """Category similarity and accessible confidence labels behave as expected."""
    assert score_category("wallet", "wallet")[0] == 1.0
    assert score_category("phone", "electronics")[0] == 0.60
    assert score_category("wallet", "keys")[0] == 0.0
    assert confidence_label_for_score(0.85) == "High"
    assert confidence_label_for_score(0.65) == "Medium"
    assert confidence_label_for_score(0.45) == "Low"
