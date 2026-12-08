"""Human-in-the-loop verification («حارس التراث الرقمي»).

A node becomes a *Verified Cultural Node* when it has `approvals_to_verify` approvals from
people other than its collector, its place pin is confirmed, and its transcript was reviewed.
Admins (institution staff) can verify or reject directly.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import serialize
from ..config import get_settings
from ..db import get_db
from ..models import Consent, Entity, Node, Place, Recording, Review, Segment, User
from ..pipeline.worker import award
from ..security import current_user
from .recordings import can_see, is_trusted, recording_view

router = APIRouter(tags=["review"])


def _node_for(db: Session, node_id: int, user: User) -> Node:
    node = db.get(Node, node_id)
    if node is None or not can_see(node.recording, user):
        raise HTTPException(404, "العقدة غير موجودة")
    if node.status in ("withdrawn",):
        raise HTTPException(409, "الرواية مسحوبة")
    return node


@router.get("/review/queue")
def queue(db: Session = Depends(get_db), user: User = Depends(current_user)):
    voted = select(Review.id).where(Review.node_id == Node.id, Review.reviewer_id == user.id)
    stmt = (select(Node).join(Recording).join(Consent, Consent.id == Recording.consent_id)
            .where(Node.status == "in_review", Recording.collector_id != user.id, ~exists(voted),
                   Consent.revoked_at.is_(None))
            .order_by(Node.approvals.desc(), Node.id).limit(50))
    if user.role == "ambassador":
        stmt = stmt.where(Consent.allow_public_text.is_(True))
    return [serialize.node_brief(n) for n in db.scalars(stmt)]


class SegmentEdit(BaseModel):
    text: str = Field(max_length=5000)


@router.patch("/segments/{seg_id}")
def correct_segment(seg_id: int, body: SegmentEdit, db: Session = Depends(get_db), user: User = Depends(current_user)):
    seg = db.get(Segment, seg_id)
    if seg is None or not can_see(seg.recording, user):
        raise HTTPException(404)
    new = body.text.strip()
    if new == seg.text:
        return serialize.segment(seg)
    first_fix = seg.text_corrected is None
    seg.text_corrected, seg.corrected_by_id = new, user.id
    if first_fix and seg.recording.collector_id != user.id:
        award(db, user.id, get_settings().points_per_review, "correction", f"segment:{seg.id}")
    db.commit()
    return serialize.segment(seg)


class NodeEdit(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    summary: str | None = None
    place_slug: str | None = None
    lat: float | None = None
    lng: float | None = None
    confirm_place: bool | None = None
    period_label: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    themes: list[str] | None = None


@router.patch("/nodes/{node_id}")
def edit_node(node_id: int, body: NodeEdit, db: Session = Depends(get_db), user: User = Depends(current_user)):
    node = _node_for(db, node_id, user)
    data = body.model_dump(exclude_unset=True)
    if "place_slug" in data:
        place = db.scalar(select(Place).where(Place.slug == data.pop("place_slug")))
        if place is None:
            raise HTTPException(400, "مكان غير معروف")
        node.place_id, node.lat, node.lng = place.id, place.lat, place.lng
    confirm = data.pop("confirm_place", None)
    for k, v in data.items():
        setattr(node, k, v)
    if confirm is not None:
        node.place_confirmed = bool(confirm) and node.lat is not None
    db.commit()
    return serialize.node_brief(node)


class EntityEdit(BaseModel):
    accepted: bool


@router.patch("/entities/{entity_id}")
def judge_entity(entity_id: int, body: EntityEdit, db: Session = Depends(get_db), user: User = Depends(current_user)):
    e = db.get(Entity, entity_id)
    if e is None or not can_see(e.recording, user):
        raise HTTPException(404)
    e.accepted = body.accepted
    db.commit()
    return serialize.entity(e)


class ReviewIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    comment: str | None = Field(default=None, max_length=2000)


@router.post("/nodes/{node_id}/review")
def review(node_id: int, body: ReviewIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = get_settings()
    node = _node_for(db, node_id, user)
    rec = node.recording
    if rec.collector_id == user.id and user.role != "admin":
        raise HTTPException(403, "لا يمكنك التصويت على تسجيلك")
    if node.status != "in_review":
        raise HTTPException(409, "العقدة ليست قيد المراجعة")
    if body.decision == "approve" and not node.place_confirmed:
        raise HTTPException(400, "أكّد موقع الرواية على الخريطة قبل الاعتماد")
    if body.decision == "reject" and not (body.comment or "").strip():
        raise HTTPException(400, "اكتب سبب الرفض ليستفيد منه السفير")
    node.reviews.append(Review(reviewer_id=user.id, decision=body.decision, comment=body.comment))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "سبق أن قيّمت هذه العقدة")
    award(db, user.id, s.points_per_review, "review", f"node:{node.id}")

    approvals = sum(1 for r in node.reviews if r.decision == "approve")
    rejects = sum(1 for r in node.reviews if r.decision == "reject")
    node.approvals = approvals
    if body.decision == "reject" and (user.role == "admin" or rejects >= s.approvals_to_verify):
        node.status = "rejected"
    elif body.decision == "approve" and (user.role == "admin" or approvals >= s.approvals_to_verify):
        node.status = "verified"
        node.verified_at = datetime.now(timezone.utc)
        award(db, rec.collector_id, s.points_per_verified_node, "verified_node", f"node:{node.id}")
    db.commit()
    return serialize.node_brief(node)


@router.get("/nodes/{node_id}")
def node_detail(node_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    node = _node_for(db, node_id, user)
    voted = any(r.reviewer_id == user.id for r in node.reviews)
    own = node.recording.collector_id == user.id and user.role != "admin"
    return {"node": serialize.node_brief(node), "recording": recording_view(node.recording, user),
            "can_vote": node.status == "in_review" and not voted and not own, "already_voted": voted,
            "is_own": node.recording.collector_id == user.id, "trusted": is_trusted(node.recording, user)}
