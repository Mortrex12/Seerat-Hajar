"""Institution dashboard (Al-Ahsa authority / Ministry of Culture / universities) and exports."""
import json
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import cidoc, serialize
from ..db import get_db
from ..models import AuditLog, Consent, LexiconTerm, Node, Place, Recording, User
from ..security import audit, require_role

router = APIRouter(tags=["dashboard"])
staff = require_role("admin", "reviewer")


@router.get("/dashboard/stats")
def dashboard(db: Session = Depends(get_db), _: User = Depends(staff)):
    by_node = dict(db.execute(select(Node.status, func.count()).group_by(Node.status)).all())
    by_rec = dict(db.execute(select(Recording.status, func.count()).group_by(Recording.status)).all())
    total_s = db.scalar(select(func.sum(Recording.duration_s))) or 0
    speech_s = db.scalar(select(func.sum(Recording.speech_s))) or 0

    verified = list(db.scalars(select(Node).where(Node.status == "verified")))
    per_month = Counter(n.verified_at.strftime("%Y-%m") for n in verified if n.verified_at)
    per_place = Counter(n.place.name_ar for n in verified if n.place)
    themes = Counter(t for n in verified for t in (n.themes or []))

    # pipeline stage timings (mean seconds per stage)
    stage_tot: dict[str, list[float]] = {}
    for log in db.scalars(select(Recording.stage_log).where(Recording.status == "transcribed")):
        for e in log or []:
            stage_tot.setdefault(e["stage"], []).append(e["seconds"])
    stage_avg = {k: round(sum(v) / len(v), 2) for k, v in stage_tot.items()}

    total_recordings = db.scalar(select(func.count()).select_from(Recording)) or 0
    top =db.scalars(select(User).where(User.role == "ambassador").order_by(User.points.desc()).limit(10))
    return {
        "nodes": by_node, "recordings": by_rec,
        "hours_recorded": round(total_s / 3600, 2), "hours_speech": round(speech_s / 3600, 2),
        "verified_per_month": dict(sorted(per_month.items())),
        "top_places": per_place.most_common(12), "top_themes": themes.most_common(10),
        "stage_avg_seconds": stage_avg,
        "lexicon": {"approved": db.scalar(select(func.count()).select_from(LexiconTerm).where(LexiconTerm.status == "approved")),
                    "proposed": db.scalar(select(func.count()).select_from(LexiconTerm).where(LexiconTerm.status == "proposed"))},
        "consents": {"active": db.scalar(select(func.count()).select_from(Consent).where(Consent.revoked_at.is_(None))),
                     "training_allowed": db.scalar(select(func.count()).select_from(Consent).where(
                         Consent.revoked_at.is_(None), Consent.allow_model_training.is_(True)))},
        "total_recordings": total_recordings,
        "top_ambassadors": [serialize.user(u) for u in top],
    }


@router.get("/dashboard/nodes")
def all_nodes(status: str | None = None, db: Session = Depends(get_db), _: User = Depends(staff)):
    stmt = select(Node).order_by(Node.id.desc()).limit(1000)
    if status:
        stmt = stmt.where(Node.status == status)
    return [serialize.node_brief(n) for n in db.scalars(stmt)]


@router.get("/dashboard/audit")
def audit_log(db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(300))
    return [{"user_id": a.user_id, "action": a.action, "target": a.target, "at": a.created_at.isoformat()} for a in rows]


@router.get("/export/cidoc.jsonld")
def export_cidoc(include_private: bool = False, db: Session = Depends(get_db),
                 user: User = Depends(require_role("admin"))):
    """Verified nodes as CIDOC-CRM JSON-LD. include_private adds non-public text/names (institution archive copy)."""
    nodes = list(db.scalars(select(Node).join(Recording).join(Consent, Consent.id == Recording.consent_id)
                            .where(Node.status == "verified", Consent.revoked_at.is_(None))))
    places = list(db.scalars(select(Place)))
    audit(db, user, "export.cidoc" + (".private" if include_private else ""), f"nodes:{len(nodes)}")
    db.commit()
    body = json.dumps(cidoc.export_graph(nodes, places, include_private), ensure_ascii=False, indent=1)
    return Response(body, media_type="application/ld+json",
                    headers={"Content-Disposition": 'attachment; filename="seerat-hajar-cidoc.jsonld"'})


@router.get("/export/training-manifest.jsonl")
def training_manifest(db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    """Human-corrected segments whose narrators allowed model training — input for ml/prepare_dataset.py."""
    rows = db.execute(select(Recording).join(Consent, Consent.id == Recording.consent_id)
                      .where(Consent.revoked_at.is_(None), Consent.allow_model_training.is_(True),
                             Recording.status == "transcribed")).scalars()
    lines = []
    for r in rows:
        for s in r.segments:
            if s.text_corrected:
                lines.append(json.dumps({"recording_id": r.id, "narrator_id": r.narrator_id, "start": s.start_s,
                                         "end": s.end_s, "text": s.text_corrected}, ensure_ascii=False))
    if not lines:
        raise HTTPException(404, "لا توجد مقاطع مصححة مسموح بتدريبها بعد")
    audit(db, user, "export.training", f"segments:{len(lines)}")
    db.commit()
    return Response("\n".join(lines) + "\n", media_type="application/x-ndjson")
