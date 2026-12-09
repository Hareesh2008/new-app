"""VerificationAgent: generates private-detail questions and fuzzy-verifies ownership."""

from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz

from app.agents.base import AgentResult, BaseAgent
from app.core.config import MAX_VERIFICATION_ATTEMPTS, get_settings
from app.services.gemini_client import GeminiClient

_QUESTION_TEMPLATES: list[tuple[tuple[str, ...], str]] = [
    (
        ("card", "id", "license", "cash", "money", "bill", "note", "coin", "receipt", "inside"),
        "What cards, cash, or contents were inside the item?",
    ),
    (
        ("sticker", "scratch", "mark", "crack", "dent", "engraving", "keychain", "tag", "patch"),
        "Describe any unique marks, scratches, stickers, or attachments on the item.",
    ),
    (
        ("brand", "lining", "pocket", "zipper", "stitch", "initial", "monogram", "name", "photo"),
        "What brand, inner detail, initials, or hidden feature distinguishes it?",
    ),
]


class VerificationAgent(BaseAgent):
    """Handles privacy-preserving ownership verification with 3-attempt lockout."""

    agent_name = "VerificationAgent"

    def __init__(self, gemini_api_key: str | None = None) -> None:
        settings = get_settings()
        self.gemini_api_key = (
            gemini_api_key if gemini_api_key is not None else settings.gemini_api_key
        ).strip()
        self.gemini_model = settings.gemini_model

    @staticmethod
    def normalize_private_details(text: str | None) -> str:
        """Normalise finder's private details before storage (never exposed publicly)."""
        if not text:
            return ""
        cleaned = re.sub(r"[^a-z0-9\s,;/-]", " ", text.lower())
        return re.sub(r"\s+", " ", cleaned).strip()

    def generate_questions(
        self,
        private_details_normalized: str | None,
        item_category: str = "",
    ) -> list[dict[str, str]]:
        """Generate non-leaking verification prompts based on private detail categories."""
        norm = (private_details_normalized or "").lower()
        secret_tokens = {tok for tok in re.findall(r"[a-z0-9]{4,}", norm)}

        client = GeminiClient(api_key=self.gemini_api_key, model=self.gemini_model)
        if client.is_enabled and norm:
            ai_questions = client.generate_verification_questions(norm, item_category)
            if ai_questions:
                safe_questions: list[dict[str, str]] = []
                for prompt_text in ai_questions:
                    lower_prompt = prompt_text.lower()
                    if not any(tok in lower_prompt for tok in secret_tokens):
                        safe_questions.append(
                            {"id": f"q{len(safe_questions) + 1}", "prompt": prompt_text.strip()}
                        )
                if len(safe_questions) >= 2:
                    return safe_questions[:3]

        questions: list[dict[str, str]] = []

        for keywords, prompt in _QUESTION_TEMPLATES:
            if any(kw in norm for kw in keywords):
                questions.append({"id": f"q{len(questions) + 1}", "prompt": prompt})

        if not questions:
            cat_label = item_category or "item"
            questions = [
                {
                    "id": "q1",
                    "prompt": f"Describe specific contents or hidden features of your {cat_label}.",
                },
                {
                    "id": "q2",
                    "prompt": (
                        "Mention any unique mark, sticker, or personal identifier "
                        "not listed publicly."
                    ),
                },
            ]
        elif len(questions) == 1:
            questions.append(
                {
                    "id": "q2",
                    "prompt": (
                        "Mention any additional unique identifier or hidden detail of the item."
                    ),
                }
            )

        return questions[:3]

    def evaluate_answers(
        self,
        private_details_normalized: str | None,
        claimant_answers: dict[str, str],
        current_attempts: int = 0,
        is_locked: bool = False,
    ) -> dict[str, Any]:
        """Compare claimant answers against private details without leaking ground truth."""
        if is_locked or current_attempts >= MAX_VERIFICATION_ATTEMPTS:
            return {
                "outcome": "needs_admin_review",
                "similarity_score": 0.0,
                "attempts": current_attempts,
                "max_attempts": MAX_VERIFICATION_ATTEMPTS,
                "is_locked": True,
                "reason": (
                    "Claim is locked after reaching maximum verification attempts; "
                    "escalated to admin."
                ),
            }

        expected = self.normalize_private_details(private_details_normalized)
        combined_answer = self.normalize_private_details(" ".join(claimant_answers.values()))

        if not expected:
            # No private details recorded by finder -> route safely to admin review.
            return {
                "outcome": "needs_admin_review",
                "similarity_score": 0.5,
                "attempts": current_attempts + 1,
                "max_attempts": MAX_VERIFICATION_ATTEMPTS,
                "is_locked": False,
                "reason": (
                    "No private details available for automated check; " "routed to admin review."
                ),
            }

        if not combined_answer:
            new_attempts = current_attempts + 1
            locked = new_attempts >= MAX_VERIFICATION_ATTEMPTS
            return {
                "outcome": "needs_admin_review" if locked else "rejected",
                "similarity_score": 0.0,
                "attempts": new_attempts,
                "max_attempts": MAX_VERIFICATION_ATTEMPTS,
                "is_locked": locked,
                "reason": (
                    "Maximum attempts reached; claim locked and escalated to admin."
                    if locked
                    else "Empty verification response; please provide specific identifying details."
                ),
            }

        # Combine token_set_ratio (handles extra words/ordering) and partial_ratio.
        token_set = fuzz.token_set_ratio(combined_answer, expected) / 100.0
        token_sort = fuzz.token_sort_ratio(combined_answer, expected) / 100.0
        partial = fuzz.partial_ratio(combined_answer, expected) / 100.0
        fuzzy_sim = round(float(0.55 * token_set + 0.25 * token_sort + 0.20 * partial), 4)

        similarity = fuzzy_sim
        semantic_note = ""
        gemini = GeminiClient(api_key=self.gemini_api_key, model=self.gemini_model)
        if gemini.is_enabled:
            judgement = gemini.judge_verification(expected, combined_answer)
            if judgement is not None:
                blended = round(0.75 * judgement.confidence + 0.25 * fuzzy_sim, 4)
                if judgement.decision == "pass" or judgement.semantic_match:
                    similarity = max(fuzzy_sim, blended)
                elif judgement.decision == "fail":
                    similarity = min(fuzzy_sim, blended)
                semantic_note = " (AI semantic check applied)"

        new_attempts = current_attempts + 1
        if similarity >= 0.72:
            outcome = "verified"
            locked = False
            reason = f"Ownership details verified (similarity={similarity:.2f}){semantic_note}."
        elif similarity >= 0.45:
            outcome = "needs_admin_review"
            locked = new_attempts >= MAX_VERIFICATION_ATTEMPTS
            reason = (
                f"Partial match on private details (similarity={similarity:.2f}); "
                "escalated for admin review."
            )
        else:
            locked = new_attempts >= MAX_VERIFICATION_ATTEMPTS
            if locked:
                outcome = "needs_admin_review"
                reason = "Verification failed 3 times; claim locked and escalated to administrator."
            else:
                outcome = "rejected"
                remaining = MAX_VERIFICATION_ATTEMPTS - new_attempts
                reason = (
                    f"Provided details did not sufficiently match ({remaining} attempt(s) left)."
                )

        return {
            "outcome": outcome,
            "similarity_score": similarity,
            "attempts": new_attempts,
            "max_attempts": MAX_VERIFICATION_ATTEMPTS,
            "is_locked": locked,
            "reason": reason,
        }

    def run(self, **kwargs: Any) -> AgentResult:
        """Generate questions (`mode='questions'`) or verify claimant answers (`mode='verify'`)."""
        mode = kwargs.get("mode", "verify")
        if mode == "questions":
            questions = self.generate_questions(
                private_details_normalized=kwargs.get("private_details_normalized"),
                item_category=str(kwargs.get("item_category", "")),
            )
            return AgentResult(
                agent_name=self.agent_name,
                success=True,
                data={"questions": questions},
                reason=f"Generated {len(questions)} ownership verification question(s).",
            )

        evaluation = self.evaluate_answers(
            private_details_normalized=kwargs.get("private_details_normalized"),
            claimant_answers=kwargs.get("claimant_answers", {}),
            current_attempts=int(kwargs.get("current_attempts", 0)),
            is_locked=bool(kwargs.get("is_locked", False)),
        )
        return AgentResult(
            agent_name=self.agent_name,
            success=True,
            score=evaluation["similarity_score"],
            data=evaluation,
            reason=evaluation["reason"],
        )
