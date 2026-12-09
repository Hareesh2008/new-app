"""OrchestratorAgent: coordinates multi-agent matching, state transitions, and audit logs."""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import AgentResult, BaseAgent
from app.agents.description_agent import DescriptionAgent
from app.agents.image_agent import ImageAgent
from app.agents.location_agent import LocationAgent
from app.agents.matching_agent import MatchingAgent, score_category
from app.agents.notification_agent import NotificationAgent
from app.agents.verification_agent import VerificationAgent
from app.core.config import DEFAULT_PICKUP_POINTS, get_settings
from app.models.audit_log import AgentAuditLog
from app.models.claim import Claim
from app.models.item import ItemReport
from app.models.match import Match
from app.models.user import User

ALLOWED_ITEM_TRANSITIONS: dict[str, frozenset[str]] = {
    "REPORTED": frozenset({"MATCHED", "ARCHIVED"}),
    "MATCHED": frozenset({"MATCHED", "CLAIM_PENDING", "ARCHIVED"}),
    "CLAIM_PENDING": frozenset({"VERIFIED", "MATCHED", "ARCHIVED"}),
    "VERIFIED": frozenset({"HANDOVER", "RECOVERED"}),
    "HANDOVER": frozenset({"RECOVERED"}),
    "RECOVERED": frozenset(),
    "ARCHIVED": frozenset(),
}


class InvalidStateTransitionError(ValueError):
    """Raised when an item state transition violates the lifecycle state machine."""


class OrchestratorAgent(BaseAgent):
    """Coordinates all specialist agents and maintains the audit trail."""

    agent_name = "OrchestratorAgent"

    def __init__(
        self,
        image_agent: ImageAgent | None = None,
        description_agent: DescriptionAgent | None = None,
        location_agent: LocationAgent | None = None,
        matching_agent: MatchingAgent | None = None,
        verification_agent: VerificationAgent | None = None,
        notification_agent: NotificationAgent | None = None,
    ) -> None:
        self.image_agent = image_agent or ImageAgent()
        self.description_agent = description_agent or DescriptionAgent()
        self.location_agent = location_agent or LocationAgent()
        self.matching_agent = matching_agent or MatchingAgent(
            image_agent=self.image_agent,
            description_agent=self.description_agent,
            location_agent=self.location_agent,
            context_aware=True,
        )
        self.verification_agent = verification_agent or VerificationAgent()
        self.notification_agent = notification_agent or NotificationAgent()

    @staticmethod
    def _ensure_utc(dt: datetime) -> datetime:
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)

    @staticmethod
    def _item_to_dict(item: ItemReport) -> dict[str, Any]:
        features = None
        if item.image_features_json:
            try:
                features = json.loads(item.image_features_json)
            except json.JSONDecodeError:
                features = None
        return {
            "id": item.id,
            "report_type": item.report_type,
            "name": item.name,
            "category": item.category,
            "description": item.description,
            "colour": item.colour,
            "brand": item.brand,
            "location": item.location,
            "event_time": item.event_time,
            "image_features": features,
        }

    def log_step(
        self,
        db: Session,
        agent_name: str,
        action: str,
        details: str,
        item_id: int | None = None,
        match_id: int | None = None,
        claim_id: int | None = None,
        actor_user_id: int | None = None,
    ) -> AgentAuditLog:
        """Persist an audit trail entry for the Agent Activity UI panel."""
        entry = AgentAuditLog(
            agent_name=agent_name,
            action=action,
            item_id=item_id,
            match_id=match_id,
            claim_id=claim_id,
            actor_user_id=actor_user_id,
            details=details,
        )
        db.add(entry)
        db.flush()
        return entry

    def transition_item_status(
        self,
        db: Session,
        item: ItemReport,
        target_status: str,
        actor_user_id: int | None = None,
        reason: str = "",
    ) -> None:
        """Validate and apply an explicit item lifecycle state transition."""
        allowed = ALLOWED_ITEM_TRANSITIONS.get(item.status, frozenset())
        if target_status not in allowed:
            raise InvalidStateTransitionError(
                f"Invalid state transition for item #{item.id}: {item.status} -> {target_status}"
            )
        prev = item.status
        item.status = target_status
        db.flush()
        self.log_step(
            db=db,
            agent_name=self.agent_name,
            action="STATE_TRANSITION",
            item_id=item.id,
            actor_user_id=actor_user_id,
            details=f"Item #{item.id} transitioned {prev} -> {target_status}. {reason}".strip(),
        )

    def _prefilter_candidates(self, db: Session, item: ItemReport) -> list[ItemReport]:
        """Pre-filter opposite-type candidates, widening window for weekend losses."""
        settings = get_settings()
        opposite_type = "found" if item.report_type == "lost" else "lost"
        anchor_time = self._ensure_utc(item.event_time)
        window_hours = settings.candidate_time_window_hours
        if anchor_time.weekday() >= 5:
            window_hours = int(window_hours * 1.5)
        window = timedelta(hours=window_hours)

        stmt = (
            select(ItemReport)
            .where(
                ItemReport.report_type == opposite_type,
                ItemReport.status.in_(("REPORTED", "MATCHED")),
                ItemReport.reporter_id != item.reporter_id,
                ItemReport.event_time >= anchor_time - window,
                ItemReport.event_time <= anchor_time + window,
            )
            .order_by(ItemReport.created_at.desc())
            .limit(100)
        )
        pool = list(db.scalars(stmt).all())
        return [cand for cand in pool if score_category(item.category, cand.category)[0] > 0.0]

    def process_new_report(self, db: Session, item: ItemReport) -> list[Match]:
        """Run full analyse -> prefilter -> score -> persist -> notify pipeline on a report."""
        self.log_step(
            db=db,
            agent_name=self.image_agent.agent_name,
            action="ANALYSE_ITEM",
            item_id=item.id,
            actor_user_id=item.reporter_id,
            details=(
                f"Analysed {item.report_type} item '{item.name}' "
                f"(category={item.category}, colour={item.colour}, "
                f"cached_image={'yes' if item.image_features_json else 'no'})."
            ),
        )

        candidates = self._prefilter_candidates(db, item)
        self.log_step(
            db=db,
            agent_name=self.agent_name,
            action="PREFILTER_CANDIDATES",
            item_id=item.id,
            actor_user_id=item.reporter_id,
            details=f"Pre-filtered {len(candidates)} opposite-type candidate(s).",
        )

        if not candidates:
            return []

        anchor_dict = self._item_to_dict(item)
        cand_dicts = [self._item_to_dict(c) for c in candidates]
        cand_by_id = {c.id: c for c in candidates}
        ranked = self.matching_agent.rank_matches(anchor_dict, cand_dicts)

        created_matches: list[Match] = []
        for match_data in ranked:
            lost_id = int(match_data["lost_item_id"])
            found_id = int(match_data["found_item_id"])
            existing = db.scalar(
                select(Match).where(
                    Match.lost_item_id == lost_id,
                    Match.found_item_id == found_id,
                )
            )
            if existing is not None:
                continue

            match_row = Match(
                lost_item_id=lost_id,
                found_item_id=found_id,
                total_score=match_data["total_score"],
                image_score=match_data["image_score"],
                description_score=match_data["description_score"],
                location_score=match_data["location_score"],
                time_score=match_data["time_score"],
                category_score=match_data["category_score"],
                confidence_label=match_data["confidence_label"],
                reasons_json=json.dumps(match_data["reasons"]),
                status="POSSIBLE",
            )
            db.add(match_row)
            db.flush()
            created_matches.append(match_row)

            self.log_step(
                db=db,
                agent_name=self.matching_agent.agent_name,
                action="MATCH_SCORED",
                item_id=item.id,
                match_id=match_row.id,
                details=(
                    f"Match #{match_row.id} (lost #{lost_id} <-> found #{found_id}) "
                    f"scored {match_row.total_score:.0%} ({match_row.confidence_label})."
                ),
            )

            other_id = found_id if item.id == lost_id else lost_id
            other_item = cand_by_id[other_id]
            if item.status in ("REPORTED", "MATCHED"):
                self.transition_item_status(
                    db,
                    item,
                    "MATCHED",
                    actor_user_id=item.reporter_id,
                    reason="Possible match found.",
                )
            if other_item.status in ("REPORTED", "MATCHED"):
                self.transition_item_status(
                    db,
                    other_item,
                    "MATCHED",
                    actor_user_id=other_item.reporter_id,
                    reason="Matched with new report.",
                )

            for recipient_id, related_id in (
                (item.reporter_id, item.id),
                (other_item.reporter_id, other_item.id),
            ):
                user = db.scalar(select(User).where(User.id == recipient_id))
                if user is not None:
                    channels = self.notification_agent.notify(
                        db=db,
                        user=user,
                        title="Potential Lost & Found Match Found",
                        message=(
                            f"A {match_row.confidence_label.lower()} confidence match "
                            f"({match_row.total_score:.0%}) was found for item #{related_id}."
                        ),
                        related_item_id=related_id,
                    )
                    self.log_step(
                        db=db,
                        agent_name=self.notification_agent.agent_name,
                        action="NOTIFY_MATCH",
                        item_id=related_id,
                        match_id=match_row.id,
                        actor_user_id=user.id,
                        details=f"Notified {user.username} via {', '.join(channels)}.",
                    )

        return created_matches

    def initiate_claim(self, db: Session, match: Match, claimant: User) -> Claim:
        """Create or return an active claim with generated verification questions."""
        existing = db.scalar(
            select(Claim).where(Claim.match_id == match.id, Claim.claimant_id == claimant.id)
        )
        if existing is not None:
            return existing

        found_item = db.scalar(select(ItemReport).where(ItemReport.id == match.found_item_id))
        lost_item = db.scalar(select(ItemReport).where(ItemReport.id == match.lost_item_id))
        assert found_item is not None and lost_item is not None

        questions = self.verification_agent.generate_questions(
            private_details_normalized=found_item.private_details_normalized,
            item_category=found_item.category,
        )
        claim = Claim(
            match_id=match.id,
            claimant_id=claimant.id,
            questions_json=json.dumps(questions),
            attempts=0,
            is_locked=False,
            status="PENDING",
        )
        db.add(claim)
        db.flush()

        match.status = "CLAIMING"
        if lost_item.status == "MATCHED":
            self.transition_item_status(
                db,
                lost_item,
                "CLAIM_PENDING",
                actor_user_id=claimant.id,
                reason="Claim initiated.",
            )
        if found_item.status == "MATCHED":
            self.transition_item_status(
                db,
                found_item,
                "CLAIM_PENDING",
                actor_user_id=claimant.id,
                reason="Claim initiated.",
            )

        self.log_step(
            db=db,
            agent_name=self.verification_agent.agent_name,
            action="GENERATE_QUESTIONS",
            item_id=found_item.id,
            match_id=match.id,
            claim_id=claim.id,
            actor_user_id=claimant.id,
            details=f"Generated {len(questions)} ownership question(s) for claim #{claim.id}.",
        )
        return claim

    def process_claim_answers(
        self,
        db: Session,
        claim: Claim,
        answers: dict[str, str],
    ) -> dict[str, Any]:
        """Verify claimant answers, update state machine, and notify relevant users."""
        match = db.scalar(select(Match).where(Match.id == claim.match_id))
        assert match is not None
        found_item = db.scalar(select(ItemReport).where(ItemReport.id == match.found_item_id))
        lost_item = db.scalar(select(ItemReport).where(ItemReport.id == match.lost_item_id))
        assert found_item is not None and lost_item is not None

        result = self.verification_agent.evaluate_answers(
            private_details_normalized=found_item.private_details_normalized,
            claimant_answers=answers,
            current_attempts=claim.attempts,
            is_locked=claim.is_locked,
        )
        claim.attempts = result["attempts"]
        claim.is_locked = result["is_locked"]
        claim.last_similarity_score = result["similarity_score"]

        outcome = result["outcome"]
        if outcome == "verified":
            claim.status = "VERIFIED"
            match.status = "CONFIRMED"
            for item in (lost_item, found_item):
                if item.status == "CLAIM_PENDING":
                    self.transition_item_status(
                        db,
                        item,
                        "VERIFIED",
                        actor_user_id=claim.claimant_id,
                        reason="Claim verified.",
                    )
            recipient_pairs = (
                (lost_item.reporter_id, lost_item.id),
                (found_item.reporter_id, found_item.id),
            )
            for uid, rel_id in recipient_pairs:
                usr = db.scalar(select(User).where(User.id == uid))
                if usr is not None:
                    self.notification_agent.notify(
                        db=db,
                        user=usr,
                        title="Ownership Verified — Ready for Handover",
                        message=f"Claim #{claim.id} passed verification and is ready for handover.",
                        related_item_id=rel_id,
                    )
        elif outcome == "needs_admin_review":
            claim.status = "NEEDS_ADMIN_REVIEW"
            claimant = db.scalar(select(User).where(User.id == claim.claimant_id))
            if claimant is not None:
                claimant.failed_verifications_count += 1
                if claimant.failed_verifications_count >= 3:
                    claimant.is_flagged_abuse = True
            admins = list(db.scalars(select(User).where(User.role == "admin")).all())
            for admin_user in admins:
                self.notification_agent.notify(
                    db=db,
                    user=admin_user,
                    title="Claim Escalated for Admin Review",
                    message=f"Claim #{claim.id} requires administrator review.",
                    related_item_id=found_item.id,
                )
        else:
            claim.status = "REJECTED"
            claimant = db.scalar(select(User).where(User.id == claim.claimant_id))
            if claimant is not None:
                claimant.failed_verifications_count += 1
                if claimant.failed_verifications_count >= 3:
                    claimant.is_flagged_abuse = True

        db.flush()
        self.log_step(
            db=db,
            agent_name=self.verification_agent.agent_name,
            action="VERIFY_ATTEMPT",
            item_id=found_item.id,
            match_id=match.id,
            claim_id=claim.id,
            actor_user_id=claim.claimant_id,
            details=f"Attempt #{claim.attempts}: outcome={outcome}. {result['reason']}",
        )
        return result

    def admin_review_claim(
        self,
        db: Session,
        claim: Claim,
        admin_user: User,
        decision: str,
        notes: str = "",
    ) -> Claim:
        """Apply an admin approval or rejection to an escalated claim."""
        match = db.scalar(select(Match).where(Match.id == claim.match_id))
        assert match is not None
        found_item = db.scalar(select(ItemReport).where(ItemReport.id == match.found_item_id))
        lost_item = db.scalar(select(ItemReport).where(ItemReport.id == match.lost_item_id))
        assert found_item is not None and lost_item is not None

        claim.reviewed_by_id = admin_user.id
        claim.admin_notes = notes
        if decision == "approve":
            claim.status = "VERIFIED"
            claim.is_locked = False
            match.status = "CONFIRMED"
            for item in (lost_item, found_item):
                if item.status == "CLAIM_PENDING":
                    self.transition_item_status(
                        db,
                        item,
                        "VERIFIED",
                        actor_user_id=admin_user.id,
                        reason="Approved by admin.",
                    )
        else:
            claim.status = "REJECTED"
            match.status = "DISMISSED"
            for item in (lost_item, found_item):
                if item.status == "CLAIM_PENDING":
                    self.transition_item_status(
                        db,
                        item,
                        "MATCHED",
                        actor_user_id=admin_user.id,
                        reason="Claim rejected by admin.",
                    )

        claimant = db.scalar(select(User).where(User.id == claim.claimant_id))
        if claimant is not None:
            self.notification_agent.notify(
                db=db,
                user=claimant,
                title=f"Admin Review Update: Claim #{claim.id}",
                message=f"An administrator {decision}d your claim. {notes}".strip(),
                related_item_id=lost_item.id,
            )

        db.flush()
        self.log_step(
            db=db,
            agent_name=self.agent_name,
            action="ADMIN_REVIEW",
            item_id=found_item.id,
            match_id=match.id,
            claim_id=claim.id,
            actor_user_id=admin_user.id,
            details=f"Admin {admin_user.username} {decision}d claim #{claim.id}.",
        )
        return claim

    def advance_claim_lifecycle(
        self,
        db: Session,
        claim: Claim,
        target_status: str,
        actor_user: User,
        pickup_point: str = "",
        handover_slot: str = "Campus Desk Hours (10:00-17:00)",
        handover_code: str | None = None,
    ) -> Claim:
        """Advance a verified claim through HANDOVER -> RECOVERED with handover code."""
        match = db.scalar(select(Match).where(Match.id == claim.match_id))
        assert match is not None
        found_item = db.scalar(select(ItemReport).where(ItemReport.id == match.found_item_id))
        lost_item = db.scalar(select(ItemReport).where(ItemReport.id == match.lost_item_id))
        assert found_item is not None and lost_item is not None

        if target_status == "HANDOVER":
            if claim.status != "VERIFIED":
                raise InvalidStateTransitionError("Only verified claims can move to HANDOVER.")
            claim.status = "HANDOVER"
            chosen_pickup = (
                pickup_point.strip()
                or DEFAULT_PICKUP_POINTS.get(found_item.location, "Campus Security Desk")
            )
            claim.pickup_point = chosen_pickup
            claim.handover_slot = handover_slot.strip() or "Campus Desk Hours (10:00-17:00)"
            if not claim.handover_code:
                claim.handover_code = secrets.token_hex(3).upper()

            for uid, rel_id in (
                (lost_item.reporter_id, lost_item.id),
                (found_item.reporter_id, found_item.id),
            ):
                usr = db.scalar(select(User).where(User.id == uid))
                if usr is not None:
                    self.notification_agent.notify(
                        db=db,
                        user=usr,
                        title="Safe Handover Scheduled",
                        message=(
                            f"Meet at {claim.pickup_point} ({claim.handover_slot}). "
                            f"One-time handover code: {claim.handover_code}"
                        ),
                        related_item_id=rel_id,
                    )
            for item in (lost_item, found_item):
                self.transition_item_status(
                    db,
                    item,
                    "HANDOVER",
                    actor_user_id=actor_user.id,
                    reason=f"Handover scheduled at {claim.pickup_point}.",
                )
        elif target_status == "RECOVERED":
            if claim.status not in ("VERIFIED", "HANDOVER"):
                raise InvalidStateTransitionError(
                    "Claim must be VERIFIED or HANDOVER to mark RECOVERED."
                )
            if claim.handover_code:
                supplied = (handover_code or "").strip().upper()
                if supplied != claim.handover_code:
                    raise InvalidStateTransitionError(
                        "Invalid or missing one-time handover code required for recovery."
                    )
            claim.status = "RECOVERED"
            for item in (lost_item, found_item):
                self.transition_item_status(
                    db,
                    item,
                    "RECOVERED",
                    actor_user_id=actor_user.id,
                    reason="Item returned to owner.",
                )
        else:
            raise InvalidStateTransitionError(
                f"Unsupported claim lifecycle target: {target_status}"
            )

        db.flush()
        return claim

    def run(self, **kwargs: Any) -> AgentResult:
        """Coordinate report processing when invoked via BaseAgent.run."""
        db: Session = kwargs["db"]
        item: ItemReport = kwargs["item"]
        matches = self.process_new_report(db, item)
        return AgentResult(
            agent_name=self.agent_name,
            success=True,
            data={"match_ids": [m.id for m in matches]},
            reason=f"Processed report #{item.id} with {len(matches)} new match(es).",
        )
