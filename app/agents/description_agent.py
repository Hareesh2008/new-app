"""DescriptionAgent: normalises text with synonyms and computes TF-IDF cosine similarity."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from app.agents.base import AgentResult, BaseAgent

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
    """Normalises item metadata and computes TF-IDF cosine similarity in [0, 1]."""

    agent_name = "DescriptionAgent"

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
        return score, reason, overlap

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
