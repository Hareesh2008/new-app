"""LocationAgent: campus location proximity graph and time-decay scoring."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from app.agents.base import AgentResult, BaseAgent
from app.core.config import DEFAULT_CAMPUS_MAP


def _ensure_utc(dt: datetime) -> datetime:
    """Normalise naive or aware datetimes to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class LocationAgent(BaseAgent):
    """Computes spatial campus similarity and temporal decay scores in [0, 1]."""

    agent_name = "LocationAgent"

    def __init__(
        self,
        campus_map: dict[str, dict[str, float]] | None = None,
        decay_hours: float = 48.0,
    ) -> None:
        self.campus_map = campus_map or DEFAULT_CAMPUS_MAP
        self.decay_hours = max(1.0, decay_hours)

    def score_location(self, location_a: str, location_b: str) -> tuple[float, str]:
        """Return campus proximity similarity in [0, 1] and an explanation."""
        loc_a = (location_a or "").strip().lower()
        loc_b = (location_b or "").strip().lower()
        if not loc_a or not loc_b:
            return 0.25, "One or both locations unspecified."
        if loc_a == loc_b:
            return 1.0, f"Exact location match ({loc_a})."

        weight = self.campus_map.get(loc_a, {}).get(loc_b)
        if weight is None:
            weight = self.campus_map.get(loc_b, {}).get(loc_a)
        if weight is None:
            return 0.25, f"Unmapped campus locations ({loc_a} vs {loc_b})."

        score = round(float(min(1.0, max(0.0, weight))), 4)
        proximity = "adjacent" if score >= 0.65 else ("nearby" if score >= 0.45 else "distant")
        return score, f"Campus map proximity ({loc_a} <-> {loc_b}): {proximity} ({score:.2f})."

    def score_time(self, lost_time: datetime, found_time: datetime) -> tuple[float, str]:
        """Compute time similarity in [0, 1] with smooth decay and pre-loss guard."""
        lost_utc = _ensure_utc(lost_time)
        found_utc = _ensure_utc(found_time)
        delta_hours = (found_utc - lost_utc).total_seconds() / 3600.0

        if delta_hours >= 0:
            score = math.exp(-delta_hours / self.decay_hours)
            score = round(float(min(1.0, max(0.0, score))), 4)
            return score, f"Found {delta_hours:.1f}h after loss (time score={score:.2f})."

        hours_before = abs(delta_hours)
        if hours_before <= 2.0:
            # Small tolerance for approximate student timestamps.
            score = round(0.5 * math.exp(-hours_before / 12.0), 4)
            return (
                score,
                f"Found {hours_before:.1f}h before reported loss within 2h timestamp tolerance.",
            )

        # Found significantly before lost is unlikely to be the same event.
        score = round(max(0.05, 0.20 * math.exp(-hours_before / 24.0)), 4)
        return (
            score,
            f"Found time precedes lost time by {hours_before:.1f}h (penalised to {score:.2f}).",
        )

    def run(self, **kwargs: Any) -> AgentResult:
        """Compute both location and time similarity for a lost/found pair."""
        loc_score, loc_reason = self.score_location(
            str(kwargs.get("lost_location", "")),
            str(kwargs.get("found_location", "")),
        )
        lost_time = kwargs.get("lost_time")
        found_time = kwargs.get("found_time")
        if isinstance(lost_time, datetime) and isinstance(found_time, datetime):
            time_score, time_reason = self.score_time(lost_time, found_time)
        else:
            time_score, time_reason = 0.5, "Timestamps missing; neutral time score applied."

        return AgentResult(
            agent_name=self.agent_name,
            success=True,
            score=loc_score,
            data={
                "location_score": loc_score,
                "location_reason": loc_reason,
                "time_score": time_score,
                "time_reason": time_reason,
            },
            reason=f"{loc_reason} {time_reason}",
        )
