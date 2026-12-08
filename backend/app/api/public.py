"""Public data: verified nodes, the featured story and visitor feedback — only what each family consented to publish."""
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import storage
from ..config import get_settings
from ..db import get_db
from ..models import Consent, Node, Place, Recording, User, Visitor
from ..pipeline.audio import to_stream_bytes

router = APIRouter(prefix="/public", tags=["public"])


def _public_nodes(db: Session):
    return db.scalars(select(Node).join(Recording).join(Consent, Consent.id == Recording.consent_id)
                      .where(Node.status == "verified", Consent.revoked_at.is_(None), Consent.allow_public_text.is_(True),
                             Node.lat.is_not(None)))


@router.get("/nodes.geojson")
def nodes_geojson(db: Session = Depends(get_db)):
    feats = []
    for n in _public_nodes(db):
        feats.append({
            "type": "Feature", "id": n.id,
            "geometry": {"type": "Point", "coordinates": [n.lng, n.lat]},
            "properties": {"id": n.id, "title": n.title, "place": n.place.name_ar if n.place else None,
                           "place_slug": n.place.slug if n.place else None, "themes": n.themes,
                           "period": n.period_label, "has_audio": n.recording.consent.allow_public_audio},
        })
    return {"type": "FeatureCollection", "features": feats}


def _node_payload(n: Node, audio_url: str | None) -> dict:
    rec = n.recording
    c = rec.consent
    nar = rec.narrator
    return {
        "id": n.id, "title": n.title, "summary": n.summary, "themes": n.themes, "period": n.period_label,
        "place": {"slug": n.place.slug, "name_ar": n.place.name_ar, "unesco_component": n.place.unesco_component,
                  "unesco_id": n.place.unesco_id, "description_ar": n.place.description_ar} if n.place else None,
        "lat": n.lat, "lng": n.lng,
        "narrator": {"name": nar.display_name if c.allow_public_name else "راوٍ من الأحساء",
                     "birth_decade": (nar.birth_year // 10 * 10) if nar.birth_year else None},
        "segments": [{"start_s": s.start_s, "end_s": s.end_s, "text": s.text} for s in rec.segments],
        "terms": [{"term": e.text, "meaning": e.note} for e in rec.entities if e.kind == "term" and e.accepted is not False],
        "audio_url": audio_url,
        "duration_s": rec.duration_s,
        "verified_at": n.verified_at.isoformat() if n.verified_at else None,
    }


@router.get("/nodes/{node_id}")
def node_public(node_id: int, db: Session = Depends(get_db)):
    n = db.get(Node, node_id)
    if n is None or n.status != "verified":
        raise HTTPException(404)
    c = n.recording.consent
    if not c.active or not c.allow_public_text:
        raise HTTPException(404)
    return _node_payload(n, f"/api/recordings/{n.recording.id}/audio" if c.allow_public_audio else None)


# ---------- featured story (the landing page, no accounts) ----------

def _featured_node(db: Session) -> Node:
    """The configured story, else the newest one whose family allowed its text and audio to be public."""
    fid = get_settings().featured_node_id
    if fid is not None:
        n = db.get(Node, fid)
    else:
        n = db.scalar(select(Node).join(Recording).join(Consent, Consent.id == Recording.consent_id)
                      .where(Recording.clean_audio_path.is_not(None), Consent.revoked_at.is_(None),
                             Consent.allow_public_text.is_(True), Consent.allow_public_audio.is_(True),
                             Node.lat.is_not(None), Node.status != "rejected")
                      .order_by(Recording.created_at.desc()).limit(1))
    if n is None:
        raise HTTPException(404, "لا توجد حكاية منشورة بعد")
    c = n.recording.consent
    if not (c.active and c.allow_public_text and c.allow_public_audio and n.recording.clean_audio_path):
        raise HTTPException(404, "لا توجد حكاية منشورة بعد")
    return n


@router.get("/featured")
def featured(db: Session = Depends(get_db)):
    return _node_payload(_featured_node(db), "/api/public/featured/audio")


_audio_cache: dict[str, tuple[bytes, str]] = {}


@router.get("/featured/audio")
def featured_audio(db: Session = Depends(get_db)):
    path = _featured_node(db).recording.clean_audio_path
    cached = _audio_cache.get(path)
    if cached is None:
        with storage.decrypted_tempfile(path, ".wav") as wav:
            cached = to_stream_bytes(wav)
        _audio_cache.clear()
        _audio_cache[path] = cached
    data, mime = cached
    return Response(data, media_type=mime, headers={"Cache-Control": "public, max-age=300"})


# ---------- visitors and likes (anonymous, one per browser) ----------

_VISITOR_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")


class VisitorIn(BaseModel):
    visitor_id: str

    @field_validator("visitor_id")
    @classmethod
    def _check(cls, v: str) -> str:
        if not _VISITOR_RE.match(v):
            raise ValueError("invalid visitor id")
        return v


class LikeIn(VisitorIn):
    liked: bool = True


def _engagement(db: Session, v: Visitor | None) -> dict:
    total = db.scalar(select(func.count()).select_from(Visitor)) or 0
    likes = db.scalar(select(func.count()).select_from(Visitor).where(Visitor.liked.is_(True))) or 0
    return {"visitors": total, "likes": likes, "liked": bool(v and v.liked)}


def _get_or_create_visitor(db: Session, visitor_id: str) -> Visitor:
    v = db.scalar(select(Visitor).where(Visitor.visitor_id == visitor_id))
    if v is None:
        v = Visitor(visitor_id=visitor_id)
        db.add(v)
        db.flush()
    return v


@router.post("/visit")
def visit(body: VisitorIn, db: Session = Depends(get_db)):
    v = _get_or_create_visitor(db, body.visitor_id)
    db.commit()
    return _engagement(db, v)


@router.post("/like")
def like(body: LikeIn, db: Session = Depends(get_db)):
    v = _get_or_create_visitor(db, body.visitor_id)
    v.liked = body.liked
    v.liked_at = datetime.now(timezone.utc) if body.liked else None
    db.commit()
    return _engagement(db, v)


@router.get("/engagement")
def engagement(db: Session = Depends(get_db)):
    return _engagement(db, None)


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    verified = db.scalar(select(func.count()).select_from(Node).where(Node.status == "verified")) or 0
    places = db.scalar(select(func.count(func.distinct(Node.place_id))).where(Node.status == "verified")) or 0
    narrators = db.scalar(select(func.count(func.distinct(Recording.narrator_id))).join(Node)
                          .where(Node.status == "verified")) or 0
    hours = (db.scalar(select(func.sum(Recording.duration_s)).where(Recording.status == "transcribed")) or 0) / 3600
    ambassadors = db.scalar(select(func.count()).select_from(User).where(User.role == "ambassador")) or 0
    return {"verified_nodes": verified, "places_covered": places, "narrators": narrators,
            "hours_recorded": round(hours, 1), "ambassadors": ambassadors,
            "unesco_components": db.scalar(select(func.count()).select_from(Place).where(Place.unesco_component.is_(True)))}


@router.get("/leaderboard")
def leaderboard(db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.role == "ambassador", User.points > 0).order_by(User.points.desc()).limit(20))
    return [{"name": u.name.split(" ")[0], "points": u.points} for u in rows]  # first name only, publicly
