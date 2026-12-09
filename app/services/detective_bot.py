"""Detective Bot NLP parser (Gemini optional with deterministic rule-based fallback)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.matching_agent import MatchingAgent
from app.core.config import CAMPUS_LOCATIONS, ITEM_CATEGORIES, get_settings
from app.models.item import ItemReport
from app.services.gemini_client import GeminiClient

_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "electronics": (
        "earphones",
        "earbuds",
        "airpods",
        "headphones",
        "headset",
        "laptop",
        "charger",
        "powerbank",
        "tablet",
        "mouse",
        "calculator",
    ),
    "wallet": ("wallet", "purse", "billfold", "cardholder", "pouch"),
    "phone": ("phone", "mobile", "smartphone", "iphone", "android", "pixel"),
    "keys": ("key", "keys", "keychain", "keyring", "fob"),
    "bag": ("bag", "backpack", "rucksack", "tote", "satchel", "duffel"),
    "id_card": ("id card", "student id", "campus card", "badge", "lanyard", "pass"),
    "book": ("book", "notebook", "textbook", "journal", "diary", "binder"),
    "accessories": ("glasses", "spectacles", "watch", "umbrella", "bottle", "flask", "cap"),
}

_KNOWN_COLOURS: tuple[str, ...] = (
    "black",
    "white",
    "navy",
    "blue",
    "red",
    "green",
    "yellow",
    "orange",
    "purple",
    "pink",
    "brown",
    "silver",
    "gold",
    "gray",
    "grey",
)

_KNOWN_BRANDS: tuple[str, ...] = (
    "boat",
    "apple",
    "samsung",
    "oneplus",
    "sony",
    "jbl",
    "fossil",
    "wildcraft",
    "nike",
    "adidas",
    "dell",
    "hp",
    "lenovo",
    "asus",
    "casio",
    "titan",
    "hydroflask",
    "puma",
)

_LOCATION_ALIASES: dict[str, str] = {
    "library": "library",
    "canteen": "canteen",
    "cafeteria": "canteen",
    "mess": "canteen",
    "auditorium": "auditorium",
    "audi": "auditorium",
    "hostel": "hostel",
    "dorm": "hostel",
    "lab": "labs",
    "labs": "labs",
    "parking": "parking",
    "sports": "sports_complex",
    "gym": "sports_complex",
    "admin": "admin_block",
    "gate": "main_gate",
    "main gate": "main_gate",
}


class DetectiveBotService:
    """Extracts structured lost-item context from chat and surfaces matching found items."""

    def __init__(self, gemini_api_key: str | None = None) -> None:
        settings = get_settings()
        self.gemini_api_key = (
            gemini_api_key if gemini_api_key is not None else settings.gemini_api_key
        ).strip()
        self.gemini_model = settings.gemini_model

    @staticmethod
    def _resolve_event_time(text: str, now: datetime | None = None) -> datetime:
        ref = now or datetime.now(UTC)
        lowered = text.lower()
        target_day = ref - timedelta(days=1) if "yesterday" in lowered else ref
        if "morning" in lowered:
            return target_day.replace(hour=9, minute=30, second=0, microsecond=0)
        if "afternoon" in lowered:
            return target_day.replace(hour=14, minute=0, second=0, microsecond=0)
        if "evening" in lowered:
            return target_day.replace(hour=18, minute=30, second=0, microsecond=0)
        if "night" in lowered:
            return target_day.replace(hour=21, minute=0, second=0, microsecond=0)
        return target_day.replace(second=0, microsecond=0)

    def _rule_based_parse(self, message: str) -> dict[str, Any]:
        lowered = message.lower()

        category = "other"
        matched_noun = ""
        for cat, keywords in _CATEGORY_KEYWORDS.items():
            for kw in keywords:
                if re.search(rf"\b{re.escape(kw)}\b", lowered):
                    category = cat
                    matched_noun = kw
                    break
            if matched_noun:
                break

        colour = ""
        for col in _KNOWN_COLOURS:
            if re.search(rf"\b{re.escape(col)}\b", lowered):
                colour = "gray" if col == "grey" else ("blue" if col == "navy" else col)
                break

        brand = ""
        for br in _KNOWN_BRANDS:
            if re.search(rf"\b{re.escape(br)}\b", lowered):
                brand = br.title() if br != "hp" else "HP"
                break

        location = ""
        for alias, canonical in _LOCATION_ALIASES.items():
            if re.search(rf"\b{re.escape(alias)}\b", lowered):
                location = canonical
                break

        event_dt = self._resolve_event_time(lowered)
        parts = [p for p in (colour, brand, matched_noun or category) if p and p != "other"]
        item_name = " ".join(parts).strip().title() if parts else "Lost campus item"

        return {
            "category": category,
            "colour": colour or "unknown",
            "brand": brand,
            "location": location or "library",
            "location_detected": bool(location),
            "event_time": event_dt.isoformat(),
            "name": item_name,
            "description": message.strip(),
        }

    def analyze_chat(self, db: Session, message: str) -> dict[str, Any]:
        """Parse natural language query, prefill fields, and search active found items."""
        parsed = self._rule_based_parse(message)
        mode_label = "Local mode"

        client = GeminiClient(api_key=self.gemini_api_key, model=self.gemini_model)
        if client.is_enabled:
            ai = client.parse_detective_query(message, ITEM_CATEGORIES, CAMPUS_LOCATIONS)
            if ai is not None:
                mode_label = "AI-enhanced"
                if ai.category.lower() in ITEM_CATEGORIES:
                    parsed["category"] = ai.category.lower()
                if ai.colour:
                    parsed["colour"] = ai.colour.lower()
                if ai.brand:
                    parsed["brand"] = ai.brand
                if ai.location.lower() in CAMPUS_LOCATIONS:
                    parsed["location"] = ai.location.lower()
                    parsed["location_detected"] = True
                if ai.item_name:
                    parsed["name"] = ai.item_name

        missing_prompts: list[str] = []
        if not parsed["brand"]:
            missing_prompts.append("Do you remember the brand or model?")
        if parsed["colour"] == "unknown":
            missing_prompts.append("What primary colour is the item?")
        if not parsed["location_detected"]:
            missing_prompts.append("Which campus building or area were you in?")

        found_items = list(
            db.scalars(
                select(ItemReport)
                .where(
                    ItemReport.report_type == "found",
                    ItemReport.status.in_(("REPORTED", "MATCHED")),
                )
                .order_by(ItemReport.created_at.desc())
                .limit(50)
            ).all()
        )

        matcher = MatchingAgent(threshold=0.35)
        anchor = {
            "id": 0,
            "report_type": "lost",
            "name": parsed["name"],
            "category": parsed["category"],
            "description": parsed["description"],
            "colour": parsed["colour"],
            "brand": parsed["brand"],
            "location": parsed["location"],
            "event_time": datetime.fromisoformat(parsed["event_time"]),
            "image_features": None,
        }
        cand_dicts = [
            {
                "id": it.id,
                "report_type": it.report_type,
                "name": it.name,
                "category": it.category,
                "description": it.description,
                "colour": it.colour,
                "brand": it.brand,
                "location": it.location,
                "event_time": it.event_time,
                "image_features": (
                    json.loads(it.image_features_json) if it.image_features_json else None
                ),
            }
            for it in found_items
        ]
        ranked = matcher.rank_matches(anchor, cand_dicts)[:5]
        by_id = {it.id: it for it in found_items}

        candidate_matches = []
        for row in ranked:
            f_item = by_id.get(int(row["found_item_id"]))
            if f_item is None:
                continue
            candidate_matches.append(
                {
                    "found_item_id": f_item.id,
                    "name": f_item.name,
                    "category": f_item.category,
                    "colour": f_item.colour,
                    "location": f_item.location,
                    "score": row["total_score"],
                    "confidence_label": row["confidence_label"],
                }
            )

        reply = (
            f"I extracted {parsed['name']} ({parsed['category']}) near "
            f"{parsed['location'].replace('_', ' ')}. "
            f"Found {len(candidate_matches)} potential match(es) and pre-filled your report form."
        )
        return {
            "reply": reply,
            "mode_label": mode_label,
            "prefill": parsed,
            "missing_prompts": missing_prompts,
            "candidate_matches": candidate_matches,
        }
