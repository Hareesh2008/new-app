"""Unit tests for NotificationAgent and OrchestratorAgent lifecycle/audit trail."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.notification_agent import NotificationAgent
from app.agents.orchestrator_agent import InvalidStateTransitionError, OrchestratorAgent
from app.agents.verification_agent import VerificationAgent
from app.core.security import hash_password
from app.models import AgentAuditLog, ItemReport, Notification, User


def _seed_users(db: Session) -> tuple[User, User, User]:
    student_a = User(
        username="stu_a",
        email="a@campus.edu",
        full_name="Student A",
        hashed_password=hash_password("Pass1234!"),
        role="student",
    )
    student_b = User(
        username="stu_b",
        email="b@campus.edu",
        full_name="Student B",
        hashed_password=hash_password("Pass1234!"),
        role="student",
    )
    admin = User(
        username="admin_u",
        email="admin@campus.edu",
        full_name="Admin User",
        hashed_password=hash_password("Admin1234!"),
        role="admin",
    )
    db.add_all([student_a, student_b, admin])
    db.commit()
    return student_a, student_b, admin


def test_notification_agent_in_app_and_pluggable_channel(db_session: Session) -> None:
    """NotificationAgent stores DB notifications and dispatches pluggable channels."""
    student_a, _, _ = _seed_users(db_session)
    agent = NotificationAgent()
    sent_whatsapp: list[str] = []
    agent.register_channel(
        "whatsapp",
        lambda user, title, _msg: bool(sent_whatsapp.append(f"{user.username}:{title}") or True),
    )

    res = agent.run(
        db=db_session,
        user=student_a,
        title="Match alert",
        message="Your black wallet may have been found.",
        channels=("in_app", "email", "whatsapp"),
    )
    db_session.commit()

    assert "in_app" in res.data["delivered_channels"]
    assert "console_log" in res.data["delivered_channels"]
    assert "whatsapp" in res.data["delivered_channels"]
    assert len(sent_whatsapp) == 1
    stored = list(db_session.scalars(select(Notification)).all())
    assert len(stored) == 1


def test_orchestrator_pipeline_state_machine_and_audit_trail(db_session: Session) -> None:
    """Orchestrator executes full match -> claim -> verify -> handover -> recovered flow."""
    student_a, student_b, _admin = _seed_users(db_session)
    t0 = datetime(2026, 12, 9, 11, 0, tzinfo=UTC)

    lost_wallet = ItemReport(
        reporter_id=student_a.id,
        report_type="lost",
        name="Black leather wallet",
        category="wallet",
        description="Black bifold leather wallet lost near library second floor",
        colour="black",
        brand="Fossil",
        location="library",
        event_time=t0,
        contact_preference="campus email",
        status="REPORTED",
    )
    found_wallet = ItemReport(
        reporter_id=student_b.id,
        report_type="found",
        name="Black leather purse",
        category="wallet",
        description="Black Fossil leather wallet found near library stairs",
        colour="black",
        brand="Fossil",
        location="library",
        event_time=t0 + timedelta(minutes=30),
        contact_preference="library help desk",
        private_details_normalized=VerificationAgent.normalize_private_details(
            "Student ID card 2024CS09 and silver guitar sticker inside"
        ),
        status="REPORTED",
    )
    db_session.add_all([lost_wallet, found_wallet])
    db_session.commit()

    orchestrator = OrchestratorAgent()

    # Invalid transition must be rejected
    with pytest.raises(InvalidStateTransitionError):
        orchestrator.transition_item_status(db_session, lost_wallet, "RECOVERED")

    matches = orchestrator.process_new_report(db_session, found_wallet)
    db_session.commit()
    assert len(matches) == 1
    assert lost_wallet.status == "MATCHED"
    assert found_wallet.status == "MATCHED"

    claim = orchestrator.initiate_claim(db_session, matches[0], student_a)
    assert lost_wallet.status == "CLAIM_PENDING"

    verify_res = orchestrator.process_claim_answers(
        db_session,
        claim,
        {"q1": "Student ID card 2024CS09 and silver guitar sticker inside"},
    )
    assert verify_res["outcome"] == "verified"
    assert lost_wallet.status == "VERIFIED"

    orchestrator.advance_claim_lifecycle(db_session, claim, "HANDOVER", student_b)
    assert lost_wallet.status == "HANDOVER"
    assert claim.handover_code is not None

    with pytest.raises(InvalidStateTransitionError):
        orchestrator.advance_claim_lifecycle(
            db_session, claim, "RECOVERED", student_a, handover_code="BAD000"
        )

    orchestrator.advance_claim_lifecycle(
        db_session,
        claim,
        "RECOVERED",
        student_a,
        handover_code=claim.handover_code,
    )
    db_session.commit()
    assert lost_wallet.status == "RECOVERED"
    assert found_wallet.status == "RECOVERED"

    # Terminal state cannot transition backwards
    with pytest.raises(InvalidStateTransitionError):
        orchestrator.transition_item_status(db_session, lost_wallet, "REPORTED")

    audit_entries = list(db_session.scalars(select(AgentAuditLog)).all())
    agent_names = {entry.agent_name for entry in audit_entries}
    assert "ImageAgent" in agent_names
    assert "MatchingAgent" in agent_names
    assert "VerificationAgent" in agent_names
    assert "NotificationAgent" in agent_names
    assert "OrchestratorAgent" in agent_names


def test_orchestrator_escalation_and_admin_review(db_session: Session) -> None:
    """Locked claims escalate to admin review and can be approved or rejected."""
    student_a, student_b, admin = _seed_users(db_session)
    t0 = datetime(2026, 12, 9, 11, 0, tzinfo=UTC)

    lost_item = ItemReport(
        reporter_id=student_a.id,
        report_type="lost",
        name="Blue backpack",
        category="bag",
        description="Blue campus backpack lost near canteen",
        colour="blue",
        brand="Wildcraft",
        location="canteen",
        event_time=t0,
        contact_preference="in-app",
        status="REPORTED",
    )
    found_item = ItemReport(
        reporter_id=student_b.id,
        report_type="found",
        name="Blue bag",
        category="bag",
        description="Blue Wildcraft backpack found at canteen",
        colour="blue",
        brand="Wildcraft",
        location="canteen",
        event_time=t0 + timedelta(minutes=20),
        contact_preference="security desk",
        private_details_normalized=VerificationAgent.normalize_private_details(
            "Contains red lab notebook and calculus textbook inside"
        ),
        status="REPORTED",
    )
    db_session.add_all([lost_item, found_item])
    db_session.commit()

    orchestrator = OrchestratorAgent()
    run_res = orchestrator.run(db=db_session, item=found_item)
    assert run_res.success is True
    assert len(run_res.data["match_ids"]) == 1

    from app.models import Match

    match = db_session.scalar(select(Match).where(Match.id == run_res.data["match_ids"][0]))
    assert match is not None

    claim = orchestrator.initiate_claim(db_session, match, student_a)
    for _ in range(3):
        outcome = orchestrator.process_claim_answers(
            db_session, claim, {"q1": "unrelated wrong answer"}
        )
    assert outcome["outcome"] == "needs_admin_review"
    assert claim.status == "NEEDS_ADMIN_REVIEW"
    assert claim.is_locked is True

    orchestrator.admin_review_claim(
        db_session, claim, admin, decision="approve", notes="Confirmed via student ID."
    )
    db_session.commit()
    assert claim.status == "VERIFIED"
    assert lost_item.status == "VERIFIED"
