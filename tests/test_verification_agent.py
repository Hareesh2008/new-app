"""Unit tests for VerificationAgent question generation, fuzzy matching, and lockout."""

from __future__ import annotations

from app.agents.verification_agent import VerificationAgent


def test_questions_never_leak_private_details() -> None:
    """Generated prompts do not expose the finder's secret strings."""
    agent = VerificationAgent()
    norm = agent.normalize_private_details(
        "Contains campus ID 2024CS09, blue metro card, and sticker of a cat inside"
    )
    res = agent.run(mode="questions", private_details_normalized=norm, item_category="wallet")
    prompts_text = " ".join(q["prompt"] for q in res.data["questions"]).lower()
    assert "2024cs09" not in prompts_text
    assert "metro" not in prompts_text
    assert "cat" not in prompts_text
    assert len(res.data["questions"]) >= 2


def test_verification_pass_borderline_and_lockout() -> None:
    """Exact/fuzzy match verifies; 3 failed attempts lock and escalate to admin."""
    agent = VerificationAgent()
    secret = agent.normalize_private_details(
        "Campus ID card for Aarav, blue metro pass, silver guitar sticker inside"
    )

    # Strong match passes
    ok = agent.run(
        mode="verify",
        private_details_normalized=secret,
        claimant_answers={
            "q1": "My campus ID card for Aarav and a blue metro pass",
            "q2": "There is a silver guitar sticker inside",
        },
        current_attempts=0,
    )
    assert ok.data["outcome"] == "verified"
    assert ok.data["is_locked"] is False

    # Repeated failures escalate and lock on attempt 3
    attempts = 0
    locked = False
    for idx in range(1, 4):
        fail = agent.evaluate_answers(
            private_details_normalized=secret,
            claimant_answers={"q1": "red umbrella and library receipt"},
            current_attempts=attempts,
            is_locked=locked,
        )
        attempts = fail["attempts"]
        locked = fail["is_locked"]
        if idx < 3:
            assert fail["outcome"] == "rejected"
            assert locked is False
        else:
            assert fail["outcome"] == "needs_admin_review"
            assert locked is True

    # Further attempts remain locked
    after_lock = agent.evaluate_answers(
        private_details_normalized=secret,
        claimant_answers={"q1": "Campus ID card for Aarav blue metro pass silver guitar sticker"},
        current_attempts=attempts,
        is_locked=locked,
    )
    assert after_lock["outcome"] == "needs_admin_review"
    assert after_lock["is_locked"] is True
