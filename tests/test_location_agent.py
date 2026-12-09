"""Unit tests for LocationAgent spatial graph and temporal decay scoring."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.agents.location_agent import LocationAgent


def test_location_exact_adjacent_and_distant() -> None:
    """Exact match scores 1.0, adjacent exceeds distant, unknown falls back safely."""
    agent = LocationAgent()
    exact, _ = agent.score_location("library", "library")
    adjacent, _ = agent.score_location("library", "admin_block")
    distant, _ = agent.score_location("library", "sports_complex")
    unknown, _ = agent.score_location("library", "observatory")

    assert exact == 1.0
    assert adjacent > distant
    assert 0.0 <= unknown <= 1.0


def test_time_decay_and_found_before_lost_handling() -> None:
    """Time score decays smoothly after loss and penalises found-before-lost gracefully."""
    agent = LocationAgent()
    t0 = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)

    same_time, _ = agent.score_time(t0, t0)
    two_hours_later, _ = agent.score_time(t0, t0 + timedelta(hours=2))
    three_days_later, _ = agent.score_time(t0, t0 + timedelta(hours=72))
    grace_before, _ = agent.score_time(t0, t0 - timedelta(hours=1))
    long_before, reason_before = agent.score_time(t0, t0 - timedelta(hours=24))

    assert same_time == 1.0
    assert two_hours_later > three_days_later
    assert grace_before > long_before
    assert long_before <= 0.20
    assert "precedes" in reason_before


def test_location_agent_run_interface() -> None:
    """BaseAgent.run returns both location and time sub-scores."""
    agent = LocationAgent()
    t0 = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
    res = agent.run(
        lost_location="library",
        found_location="canteen",
        lost_time=t0,
        found_time=t0 + timedelta(hours=1),
    )
    assert res.success is True
    assert res.data["location_score"] > 0.65
    assert res.data["time_score"] > 0.90
