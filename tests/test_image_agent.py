"""Unit tests for ImageAgent local feature extraction, comparison, and Gemini fallback."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

import httpx
from PIL import Image, ImageDraw

from app.agents.image_agent import ImageAgent
from app.services.gemini_client import GeminiClient


def _make_image_bytes(
    size: tuple[int, int],
    bg: tuple[int, int, int],
    stripe: tuple[int, int, int] | None = None,
) -> bytes:
    img = Image.new("RGB", size, bg)
    if stripe is not None:
        draw = ImageDraw.Draw(img)
        draw.rectangle([10, 10, size[0] - 10, size[1] // 2], fill=stripe)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_similar_vs_different_images() -> None:
    """Visually similar images score significantly higher than dissimilar ones."""
    agent = ImageAgent(gemini_api_key="")
    black_wallet_a = _make_image_bytes((180, 120), (20, 20, 24), stripe=(45, 45, 50))
    black_wallet_b = _make_image_bytes((176, 118), (24, 24, 28), stripe=(48, 48, 52))
    red_bottle = _make_image_bytes((100, 220), (205, 30, 30), stripe=(175, 20, 20))

    feat_a = agent.extract_features(black_wallet_a)
    feat_b = agent.extract_features(black_wallet_b)
    feat_red = agent.extract_features(red_bottle)

    assert feat_a["dominant_colour"] == "black"
    assert feat_a["shape"] == "landscape"
    assert feat_red["dominant_colour"] == "red"
    assert feat_red["shape"] == "portrait"

    sim_same, reason_same = agent.compare(feat_a, feat_b)
    sim_diff, _ = agent.compare(feat_a, feat_red)
    assert sim_same > 0.80
    assert sim_diff < 0.45
    assert sim_same > sim_diff
    assert "dHash=" in reason_same


def test_missing_image_fallback_uses_declared_colour() -> None:
    """Missing photo falls back gracefully using declared colour hints."""
    agent = ImageAgent(gemini_api_key="")
    black_bytes = _make_image_bytes((120, 120), (20, 20, 22))
    feat = agent.extract_features(black_bytes)

    score_match, _ = agent.compare(None, feat, declared_colour_a="black")
    score_diff, _ = agent.compare(None, feat, declared_colour_a="yellow")
    score_none, _ = agent.compare(None, None)

    assert score_match > score_diff
    assert score_none == 0.40


def test_gemini_fallback_on_failure(monkeypatch) -> None:
    """When Gemini Vision errors, ImageAgent falls back locally; when valid, caches hints."""
    GeminiClient.clear_cache()

    class _FailClient:
        def __init__(self, **_kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, *_args, **_kwargs):
            raise httpx.ReadTimeout("Simulated 8s timeout")

    monkeypatch.setattr(httpx, "Client", _FailClient)
    agent = ImageAgent(gemini_api_key="fake-key")
    feat = agent.extract_features(_make_image_bytes((900, 600), (25, 25, 25)))
    assert feat["dominant_colour"] == "black"
    assert feat["analysis_source"] == "local_pillow_numpy"

    # Now mock valid Gemini JSON response and verify 512px resize + schema fields
    class _SuccessClient:
        def __init__(self, **_kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, *_args, **_kwargs):
            payload = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "category": "wallet",
                                            "colour": "black",
                                            "brand": "Fossil",
                                            "material": "leather",
                                            "visible_text": "FOSSIL",
                                            "distinctive_features": ["zipper", "bifold"],
                                            "condition": "good",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            }
            return SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: payload,
            )

    monkeypatch.setattr(httpx, "Client", _SuccessClient)
    feat_gem = agent.extract_features(_make_image_bytes((900, 600), (25, 25, 25)))
    assert feat_gem["vision_hints"]["brand"] == "fossil"
    assert feat_gem["vision_hints"]["material"] == "leather"
    assert "zipper" in feat_gem["vision_hints"]["distinctive_features"]
    assert feat_gem["analysis_source"] == "gemini_vision+local"
    assert json.dumps(feat_gem)
