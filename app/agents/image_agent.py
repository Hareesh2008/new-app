"""ImageAgent: extracts visual features locally (Pillow+numpy) with optional Gemini fallback."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from app.agents.base import AgentResult, BaseAgent
from app.core.config import get_settings

logger = logging.getLogger("lost_found_detective.image_agent")

# Named colour centroids in RGB for dominant colour classification.
_NAMED_COLOURS: dict[str, tuple[int, int, int]] = {
    "black": (25, 25, 28),
    "white": (240, 240, 240),
    "gray": (128, 128, 128),
    "silver": (192, 192, 198),
    "brown": (120, 72, 38),
    "red": (200, 40, 40),
    "orange": (225, 125, 35),
    "yellow": (230, 205, 50),
    "green": (45, 150, 65),
    "cyan": (45, 175, 195),
    "blue": (45, 85, 200),
    "purple": (130, 60, 170),
    "pink": (225, 130, 170),
    "gold": (212, 175, 55),
}

_HIST_BINS_PER_CHANNEL = 4  # 4 x 4 x 4 = 64-dim colour histogram


def _classify_rgb_colour(rgb: tuple[float, float, float]) -> str:
    """Map an RGB triplet to the closest named colour."""
    r, g, b = rgb
    best_name = "gray"
    best_dist = float("inf")
    for name, (cr, cg, cb) in _NAMED_COLOURS.items():
        dist = (r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2
        if dist < best_dist:
            best_dist = dist
            best_name = name
    return best_name


def _compute_dhash(img: Image.Image, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (dHash) hex string."""
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = np.asarray(gray, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = diff.flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bool(bit))
    return f"{value:016x}"


def _dhash_similarity(hex_a: str, hex_b: str) -> float:
    """Return normalised Hamming similarity in [0, 1] between two 64-bit hex hashes."""
    if not hex_a or not hex_b:
        return 0.0
    xor_val = int(hex_a, 16) ^ int(hex_b, 16)
    distance = xor_val.bit_count()
    return max(0.0, 1.0 - (distance / 64.0))


def _compute_histogram(img: Image.Image) -> list[float]:
    """Compute an L1-normalised 64-bin RGB colour histogram."""
    small = img.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.uint8)
    bins = np.floor_divide(arr, 256 // _HIST_BINS_PER_CHANNEL)
    flat_idx = bins[:, :, 0] * 16 + bins[:, :, 1] * 4 + bins[:, :, 2]
    hist = np.bincount(flat_idx.ravel(), minlength=64).astype(np.float64)
    total = hist.sum()
    if total > 0:
        hist /= total
    return [round(float(x), 6) for x in hist]


def _histogram_similarity(hist_a: list[float], hist_b: list[float]) -> float:
    """Compute histogram intersection similarity in [0, 1]."""
    if not hist_a or not hist_b or len(hist_a) != len(hist_b):
        return 0.0
    a = np.asarray(hist_a, dtype=np.float64)
    b = np.asarray(hist_b, dtype=np.float64)
    return float(np.clip(np.minimum(a, b).sum(), 0.0, 1.0))


class ImageAgent(BaseAgent):
    """Analyses item photos locally with Pillow+numpy and optionally Gemini Vision."""

    agent_name = "ImageAgent"

    def __init__(self, analysis_size: int | None = None, gemini_api_key: str | None = None) -> None:
        settings = get_settings()
        self.analysis_size = analysis_size or settings.image_analysis_size
        self.gemini_api_key = (
            gemini_api_key if gemini_api_key is not None else settings.gemini_api_key
        ).strip()
        self.gemini_model = settings.gemini_model

    def extract_features(self, image_source: Path | bytes) -> dict[str, Any]:
        """Extract cached visual features from an image file path or raw bytes."""
        raw_bytes = (
            image_source.read_bytes() if isinstance(image_source, Path) else image_source
        )
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            img = ImageOps.exif_transpose(opened).convert("RGB")
            orig_w, orig_h = img.size
            aspect_ratio = round(orig_w / max(orig_h, 1), 4)
            shape = (
                "square"
                if 0.85 <= aspect_ratio <= 1.15
                else ("landscape" if aspect_ratio > 1.15 else "portrait")
            )

            img.thumbnail((self.analysis_size, self.analysis_size), Image.Resampling.LANCZOS)
            arr = np.asarray(img, dtype=np.float64)
            mean_rgb = tuple(arr.mean(axis=(0, 1)).tolist())
            dominant_colour = _classify_rgb_colour(mean_rgb)  # type: ignore[arg-type]
            histogram = _compute_histogram(img)
            dhash = _compute_dhash(img)

        features: dict[str, Any] = {
            "dominant_colour": dominant_colour,
            "mean_rgb": [round(c, 2) for c in mean_rgb],
            "histogram": histogram,
            "dhash": dhash,
            "aspect_ratio": aspect_ratio,
            "shape": shape,
            "analysis_source": "local_pillow_numpy",
            "vision_hints": {},
        }

        if self.gemini_api_key:
            hints = self._extract_gemini_hints(raw_bytes)
            if hints:
                features["vision_hints"] = hints
                features["analysis_source"] = "gemini_vision+local"

        return features

    def _extract_gemini_hints(self, raw_bytes: bytes) -> dict[str, Any]:
        """Optionally query Gemini Vision for structured item hints; fall back silently."""
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self.gemini_api_key)
            prompt = (
                "Identify the single campus lost/found object in this photo. "
                "Return strict JSON with keys: category, colour, brand, visible_features "
                "(list of short strings)."
            )
            response = client.models.generate_content(
                model=self.gemini_model,
                contents=[
                    types.Part.from_bytes(data=raw_bytes, mime_type="image/jpeg"),
                    prompt,
                ],
            )
            text = (response.text or "").strip()
            if text.startswith("```"):
                text = text.strip("`").removeprefix("json").strip()
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return {
                    "category": str(parsed.get("category", "")).lower(),
                    "colour": str(parsed.get("colour", "")).lower(),
                    "brand": str(parsed.get("brand", "")).lower(),
                    "visible_features": [
                        str(x).lower() for x in parsed.get("visible_features", [])[:6]
                    ],
                }
        except Exception as exc:  # noqa: BLE001 - intentional graceful fallback
            logger.warning("Gemini vision unavailable, using local fallback: %s", exc)
        return {}

    def compare(
        self,
        features_a: dict[str, Any] | None,
        features_b: dict[str, Any] | None,
        declared_colour_a: str = "",
        declared_colour_b: str = "",
    ) -> tuple[float, str]:
        """Compute visual similarity in [0, 1] and an explanation string."""
        if features_a and features_b:
            hist_sim = _histogram_similarity(
                features_a.get("histogram", []),
                features_b.get("histogram", []),
            )
            hash_sim = _dhash_similarity(
                str(features_a.get("dhash", "")),
                str(features_b.get("dhash", "")),
            )
            ar_a = float(features_a.get("aspect_ratio", 1.0))
            ar_b = float(features_b.get("aspect_ratio", 1.0))
            ratio_diff = abs(ar_a - ar_b) / max(ar_a, ar_b, 1.0)
            shape_sim = max(0.0, 1.0 - ratio_diff)

            dom_a = str(features_a.get("dominant_colour", "")).lower()
            dom_b = str(features_b.get("dominant_colour", "")).lower()
            colour_bonus = 0.08 if dom_a and dom_a == dom_b else 0.0

            raw_score = 0.45 * hist_sim + 0.35 * hash_sim + 0.20 * shape_sim + colour_bonus
            score = round(float(min(1.0, max(0.0, raw_score))), 4)
            reason = (
                f"Visual comparison: colour={dom_a or 'unknown'} vs {dom_b or 'unknown'}, "
                f"histogram={hist_sim:.2f}, dHash={hash_sim:.2f}, shape={shape_sim:.2f}"
            )
            return score, reason

        # Graceful fallback when one or both reports have no uploaded photo.
        colour_a = (
            str(features_a.get("dominant_colour", "")).lower()
            if features_a
            else declared_colour_a.strip().lower()
        )
        colour_b = (
            str(features_b.get("dominant_colour", "")).lower()
            if features_b
            else declared_colour_b.strip().lower()
        )
        if colour_a and colour_b:
            if colour_a == colour_b:
                return (
                    0.65,
                    f"Missing photo on one/both items; colours match ({colour_a}).",
                )
            return 0.20, f"Missing photo; colours differ ({colour_a} vs {colour_b})."
        return 0.40, "No photos uploaded; neutral visual score applied."

    def run(self, **kwargs: Any) -> AgentResult:
        """Run feature extraction (`image_source`) or comparison (`features_a`, `features_b`)."""
        if "image_source" in kwargs:
            features = self.extract_features(kwargs["image_source"])
            return AgentResult(
                agent_name=self.agent_name,
                success=True,
                data={"features": features},
                reason=f"Extracted {features['dominant_colour']} {features['shape']} features.",
            )

        score, reason = self.compare(
            features_a=kwargs.get("features_a"),
            features_b=kwargs.get("features_b"),
            declared_colour_a=kwargs.get("declared_colour_a", ""),
            declared_colour_b=kwargs.get("declared_colour_b", ""),
        )
        return AgentResult(
            agent_name=self.agent_name,
            success=True,
            score=score,
            data={"image_score": score},
            reason=reason,
        )
