"""Unit tests for DescriptionAgent text normalisation, synonyms, and cosine scoring."""

from __future__ import annotations

from app.agents.description_agent import DescriptionAgent


def test_synonym_normalization() -> None:
    """Campus synonyms map to canonical tokens and stopwords are removed."""
    agent = DescriptionAgent()
    tokens = agent.normalize_tokens("I lost my black leather purse and mobile near the library")
    assert "wallet" in tokens
    assert "phone" in tokens
    assert "black" in tokens
    assert "my" not in tokens
    assert "the" not in tokens


def test_description_similarity_with_synonyms() -> None:
    """Items described with synonyms ('purse' vs 'wallet') achieve high similarity."""
    agent = DescriptionAgent()
    lost = {
        "name": "Black leather wallet",
        "colour": "black",
        "brand": "Fossil",
        "description": "Bi-fold wallet with zipper pocket lost near library desk",
    }
    found_match = {
        "name": "Dark purse",
        "colour": "black",
        "brand": "Fossil",
        "description": "Leather billfold purse with zipper found on library table",
    }
    found_unrelated = {
        "name": "Blue water bottle",
        "colour": "blue",
        "brand": "HydroFlask",
        "description": "Metal insulated sports flask left at gym",
    }

    res_match = agent.run(item_a=lost, item_b=found_match)
    res_unrel = agent.run(item_a=lost, item_b=found_unrelated)

    assert res_match.score is not None and res_unrel.score is not None
    assert res_match.score > 0.60
    assert res_unrel.score < 0.20
    assert "wallet" in res_match.data["matched_terms"]


def test_empty_descriptions_handled_gracefully() -> None:
    """Empty input returns 0.0 score without raising."""
    agent = DescriptionAgent()
    score, _reason, overlap = agent.compare({}, {})
    assert score == 0.0
    assert overlap == []
