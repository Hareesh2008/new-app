"""MatchingAgent: combines Image, Description, Location, Time, and Category scores."""

from __future__ import annotations

from typing import Any

from app.agents.base import AgentResult, BaseAgent
from app.agents.description_agent import DescriptionAgent
from app.agents.image_agent import ImageAgent
from app.agents.location_agent import LocationAgent
from app.core.config import get_settings

_RELATED_CATEGORIES: dict[frozenset[str], float] = {
    frozenset({"phone", "electronics"}): 0.60,
    frozenset({"wallet", "bag"}): 0.40,
    frozenset({"wallet", "accessories"}): 0.45,
    frozenset({"wallet", "id_card"}): 0.50,
    frozenset({"keys", "accessories"}): 0.40,
    frozenset({"electronics", "accessories"}): 0.35,
}


def score_category(cat_a: str, cat_b: str) -> tuple[float, str]:
    """Return category similarity in [0, 1] and an explanation."""
    a = (cat_a or "").strip().lower()
    b = (cat_b or "").strip().lower()
    if not a or not b:
        return 0.0, "Category missing."
    if a == b:
        return 1.0, f"Exact category match ({a})."
    related = _RELATED_CATEGORIES.get(frozenset({a, b}))
    if related is not None:
        return related, f"Related categories ({a} ~ {b})."
    return 0.0, f"Different categories ({a} vs {b})."


def confidence_label_for_score(score: float) -> str:
    """Map numeric score in [0, 1] to accessible text confidence label."""
    if score >= 0.80:
        return "High"
    if score >= 0.60:
        return "Medium"
    return "Low"


class MatchingAgent(BaseAgent):
    """Scores and ranks lost-found pairs using configurable weighted factors."""

    agent_name = "MatchingAgent"

    def __init__(
        self,
        image_agent: ImageAgent | None = None,
        description_agent: DescriptionAgent | None = None,
        location_agent: LocationAgent | None = None,
        weights: dict[str, float] | None = None,
        threshold: float | None = None,
        context_aware: bool = False,
    ) -> None:
        settings = get_settings()
        self.image_agent = image_agent or ImageAgent()
        self.description_agent = description_agent or DescriptionAgent()
        self.location_agent = location_agent or LocationAgent()
        self.weights = weights or settings.matching_weights
        self.threshold = settings.match_threshold if threshold is None else threshold
        self.context_aware = context_aware

    def score_pair(
        self,
        lost_item: dict[str, Any],
        found_item: dict[str, Any],
    ) -> dict[str, Any]:
        """Compute weighted match score with context-aware weekend/same-building adjustments."""
        img_score, img_reason = self.image_agent.compare(
            features_a=lost_item.get("image_features"),
            features_b=found_item.get("image_features"),
            declared_colour_a=str(lost_item.get("colour", "")),
            declared_colour_b=str(found_item.get("colour", "")),
        )
        desc_score, desc_reason, _ = self.description_agent.compare(lost_item, found_item)
        loc_a = str(lost_item.get("location", ""))
        loc_b = str(found_item.get("location", ""))
        loc_score, loc_reason = self.location_agent.score_location(loc_a, loc_b)

        lost_dt = lost_item["event_time"]
        is_weekend = hasattr(lost_dt, "weekday") and lost_dt.weekday() >= 5
        if is_weekend:
            weekend_loc = LocationAgent(
                campus_map=self.location_agent.campus_map,
                decay_hours=self.location_agent.decay_hours * 1.5,
            )
            time_score, time_reason = weekend_loc.score_time(lost_dt, found_item["event_time"])
            time_reason = f"{time_reason} (Weekend window extended)"
        else:
            time_score, time_reason = self.location_agent.score_time(
                lost_dt, found_item["event_time"]
            )

        cat_score, cat_reason = score_category(
            str(lost_item.get("category", "")),
            str(found_item.get("category", "")),
        )

        # Context boost: when context_aware=True and both items are in the same building,
        # boost location weight while keeping total weight sum == 1.0.
        same_building = bool(loc_a and loc_b and loc_a.strip().lower() == loc_b.strip().lower())
        w = dict(self.weights)
        if (
            self.context_aware
            and same_building
            and w
            == {
                "image": 0.35,
                "description": 0.25,
                "location": 0.20,
                "time": 0.10,
                "category": 0.10,
            }
        ):
            w = {
                "image": 0.33,
                "description": 0.23,
                "location": 0.25,
                "time": 0.09,
                "category": 0.10,
            }
            loc_reason = f"{loc_reason} (Same-building weight boost applied)"
        total = (
            w["image"] * img_score
            + w["description"] * desc_score
            + w["location"] * loc_score
            + w["time"] * time_score
            + w["category"] * cat_score
        )
        total_score = round(float(min(1.0, max(0.0, total))), 4)
        reasons = [
            {"factor": "image", "score": img_score, "weight": w["image"], "reason": img_reason},
            {
                "factor": "description",
                "score": desc_score,
                "weight": w["description"],
                "reason": desc_reason,
            },
            {
                "factor": "location",
                "score": loc_score,
                "weight": w["location"],
                "reason": loc_reason,
            },
            {"factor": "time", "score": time_score, "weight": w["time"], "reason": time_reason},
            {
                "factor": "category",
                "score": cat_score,
                "weight": w["category"],
                "reason": cat_reason,
            },
        ]

        return {
            "lost_item_id": lost_item.get("id"),
            "found_item_id": found_item.get("id"),
            "total_score": total_score,
            "image_score": img_score,
            "description_score": desc_score,
            "location_score": loc_score,
            "time_score": time_score,
            "category_score": cat_score,
            "confidence_label": confidence_label_for_score(total_score),
            "is_possible_match": total_score >= self.threshold,
            "reasons": reasons,
        }

    def rank_matches(
        self,
        anchor_item: dict[str, Any],
        candidates: list[dict[str, Any]],
        include_below_threshold: bool = False,
    ) -> list[dict[str, Any]]:
        """Score all candidates against anchor_item and return sorted matches."""
        is_anchor_lost = anchor_item.get("report_type") == "lost"
        scored: list[dict[str, Any]] = []
        for candidate in candidates:
            lost = anchor_item if is_anchor_lost else candidate
            found = candidate if is_anchor_lost else anchor_item
            result = self.score_pair(lost, found)
            if include_below_threshold or result["is_possible_match"]:
                scored.append(result)

        scored.sort(key=lambda item: item["total_score"], reverse=True)
        return scored

    def run(self, **kwargs: Any) -> AgentResult:
        """Score an anchor item against candidate opposite-type items."""
        anchor_item = kwargs["anchor_item"]
        candidates = kwargs.get("candidates", [])
        include_below = bool(kwargs.get("include_below_threshold", False))
        ranked = self.rank_matches(anchor_item, candidates, include_below_threshold=include_below)
        top_score = ranked[0]["total_score"] if ranked else 0.0
        return AgentResult(
            agent_name=self.agent_name,
            success=True,
            score=top_score,
            data={"matches": ranked},
            reason=(
                f"Evaluated {len(candidates)} candidate(s); "
                f"{len(ranked)} above threshold {self.threshold:.2f}."
            ),
        )
