"""DescriptionAgent: normalises text with synonyms and computes TF-IDF cosine similarity."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from app.agents.base import AgentResult, BaseAgent
from app.core.config import get_settings
from app.services.gemini_client import GeminiClient

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "at",
        "by",
        "for",
        "from",
        "found",
        "had",
        "has",
        "have",
        "i",
        "in",
        "inside",
        "is",
        "it",
        "item",
        "lost",
        "my",
        "near",
        "of",
        "on",
        "or",
        "please",
        "some",
        "that",
        "the",
        "this",
        "to",
        "was",
        "with",
    }
)

_SYNONYMS: dict[str, str] = {
    "mobile": "phone",
    "cell": "phone",
    "cellphone": "phone",
    "smartphone": "phone",
    "iphone": "phone",
    "android": "phone",
    "purse": "wallet",
    "billfold": "wallet",
    "cardholder": "wallet",
    "pouch": "wallet",
    "rucksack": "bag",
    "knapsack": "bag",
    "backpack": "bag",
    "satchel": "bag",
    "tote": "bag",
    "spectacles": "glasses",
    "eyeglasses": "glasses",
    "specs": "glasses",
    "earbuds": "headphones",
    "earphones": "headphones",
    "airpods": "headphones",
    "headset": "headphones",
    "keychain": "keys",
    "keyring": "keys",
    "key": "keys",
    "grey": "gray",
    "colour": "color",
    "bifold": "leather",
    "bi-fold": "leather",
}


class DescriptionAgent(BaseAgent):
    """Normalises item metadata and computes TF-IDF + optional Gemini semantic similarity."""

    agent_name = "DescriptionAgent"

    def __init__(self, gemini_api_key: str | None = None) -> None:
        settings = get_settings()
        self.gemini_api_key = (
            gemini_api_key if gemini_api_key is not None else settings.gemini_api_key
        ).strip()
        self.gemini_model = settings.gemini_model

    def normalize_tokens(self, text: str) -> list[str]:
        """Lowercase, strip punctuation, remove stopwords, and canonicalise synonyms."""
        cleaned = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
        tokens: list[str] = []
        for raw in cleaned.split():
            if len(raw) <= 1 or raw in _STOPWORDS:
                continue
            canonical = _SYNONYMS.get(raw, raw)
            if canonical not in _STOPWORDS:
                tokens.append(canonical)
        return tokens

    def _build_weighted_tokens(self, item_data: dict[str, Any]) -> list[str]:
        """Combine name, colour, brand, and description with field emphasis."""
        name_tokens = self.normalize_tokens(str(item_data.get("name", "")))
        colour_tokens = self.normalize_tokens(str(item_data.get("colour", "")))
        brand_tokens = self.normalize_tokens(str(item_data.get("brand", "")))
        desc_tokens = self.normalize_tokens(str(item_data.get("description", "")))
        return name_tokens * 2 + colour_tokens * 2 + brand_tokens * 2 + desc_tokens

    def compare(
        self,
        item_a: dict[str, Any],
        item_b: dict[str, Any],
    ) -> tuple[float, str, list[str]]:
        """Compute TF-IDF cosine similarity in [0, 1] plus overlapping canonical terms."""
        tokens_a = self._build_weighted_tokens(item_a)
        tokens_b = self._build_weighted_tokens(item_b)

        if not tokens_a or not tokens_b:
            return 0.0, "Insufficient text details to compare descriptions.", []

        tf_a = Counter(tokens_a)
        tf_b = Counter(tokens_b)
        vocab = set(tf_a) | set(tf_b)

        # Smooth 2-document IDF emphasises terms shared selectively vs boilerplate.
        vec_a: dict[str, float] = {}
        vec_b: dict[str, float] = {}
        for term in vocab:
            df = int(term in tf_a) + int(term in tf_b)
            idf = math.log((2.0 + 1.0) / (df + 0.5)) + 1.0
            vec_a[term] = tf_a[term] * idf
            vec_b[term] = tf_b[term] * idf

        dot = sum(vec_a[t] * vec_b[t] for t in vocab)
        norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
        norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
        cosine = dot / (norm_a * norm_b) if norm_a > 0 and norm_b > 0 else 0.0

        overlap = sorted(set(tokens_a) & set(tokens_b))
        score = round(float(min(1.0, max(0.0, cosine))), 4)
        if overlap:
            reason = f"Shared normalised terms: {', '.join(overlap[:8])} (cosine={score:.2f})."
        else:
            reason = "No shared descriptive terms after normalisation."

        client = GeminiClient(api_key=self.gemini_api_key, model=self.gemini_model)
        if client.is_enabled:
            sem = client.compare_descriptions(item_a, item_b)
            if sem is not None:
                blended = 0.5 * score + 0.5 * sem.semantic_similarity
                score = round(float(min(1.0, max(0.0, blended))), 4)
                detail = sem.reason or f"{sem.semantic_similarity:.2f}"
                reason = f"{reason} AI semantic check: {detail}."

        return score, reason, overlap

    def suggest_improvement(self, item_fields: dict[str, Any]) -> dict[str, Any]:
        """Suggest clearer phrasing and missing details for a draft report."""
        name = str(item_fields.get("name", "")).strip()
        colour = str(item_fields.get("colour", "")).strip()
        brand = str(item_fields.get("brand", "")).strip()
        desc = str(item_fields.get("description", "")).strip()

        missing_hints: list[str] = []
        if not brand:
            missing_hints.append("Add the brand or model name if visible.")
        if not colour:
            missing_hints.append("Specify the primary and accent colours.")
        if len(desc.split()) < 6:
            missing_hints.append("Mention size, material, or distinctive scratches/stickers.")

        client = GeminiClient(api_key=self.gemini_api_key, model=self.gemini_model)
        if client.is_enabled:
            ai_res = client.improve_description(item_fields)
            if ai_res is not None:
                return {
                    "improved_description": ai_res.improved_description,
                    "missing_hints": ai_res.missing_hints or missing_hints,
                    "mode": "AI-enhanced",
                }

        parts = [p for p in (colour, brand, name) if p]
        prefix = " ".join(parts).strip()
        improved = desc if not prefix else f"{prefix} — {desc}".strip(" —")
        return {
            "improved_description": improved or "Describe colour, brand, material, and location.",
            "missing_hints": missing_hints,
            "mode": "Local mode",
        }

    def run(self, **kwargs: Any) -> AgentResult:
        """Compare two item dictionaries (`item_a`, `item_b`)."""
        item_a = kwargs.get("item_a", {})
        item_b = kwargs.get("item_b", {})
        score, reason, overlap = self.compare(item_a, item_b)
        return AgentResult(
            agent_name=self.agent_name,
            success=True,
            score=score,
            data={"description_score": score, "matched_terms": overlap},
            reason=reason,
        )
