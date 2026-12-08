"""Model -> JSON dicts for API responses (kept explicit so private fields never leak by accident)."""
from __future__ import annotations

from .models import Consent, Entity, Narrator, Node, Place, Recording, Segment, User


def user(u: User, private: bool = False) -> dict:
    d = {"id": u.id, "name": u.name, "role": u.role, "points": u.points}
    if private:
        d |= {"email": u.email, "is_minor": u.is_minor, "guardian_name": u.guardian_name}
    return d


def place(p: Place) -> dict:
    return {"id": p.id, "slug": p.slug, "name_ar": p.name_ar, "name_en": p.name_en, "kind": p.kind, "lat": p.lat,
            "lng": p.lng, "aliases": p.aliases, "unesco_component": p.unesco_component, "unesco_id": p.unesco_id,
            "coord_precision": p.coord_precision, "description_ar": p.description_ar}


def consent(c: Consent) -> dict:
    return {"id": c.id, "narrator_id": c.narrator_id, "form_version": c.form_version, "witness_name": c.witness_name,
            "witness_relation": c.witness_relation, "allow_archive": c.allow_archive,
            "allow_public_text": c.allow_public_text, "allow_public_audio": c.allow_public_audio,
            "allow_public_name": c.allow_public_name, "allow_model_training": c.allow_model_training,
            "has_spoken_consent": bool(c.spoken_consent_path), "signed_at": c.signed_at.isoformat(),
            "revoked_at": c.revoked_at.isoformat() if c.revoked_at else None, "active": c.active}


def narrator(n: Narrator) -> dict:
    active = [c for c in n.consents if c.active]
    return {"id": n.id, "display_name": n.display_name, "birth_year": n.birth_year, "gender": n.gender,
            "hometown": place(n.hometown) if n.hometown else None, "relation_to_collector": n.relation_to_collector,
            "active_consent": consent(active[-1]) if active else None}


def segment(s: Segment) -> dict:
    return {"id": s.id, "idx": s.idx, "start_s": s.start_s, "end_s": s.end_s, "text_asr": s.text_asr,
            "text_corrected": s.text_corrected, "text": s.text, "avg_logprob": s.avg_logprob}


def entity(e: Entity) -> dict:
    return {"id": e.id, "kind": e.kind, "text": e.text, "normalized": e.normalized, "note": e.note, "source": e.source,
            "confidence": e.confidence, "accepted": e.accepted,
            "place": {"id": e.place.id, "slug": e.place.slug, "name_ar": e.place.name_ar} if e.place else None}


def node_brief(n: Node) -> dict:
    return {"id": n.id, "recording_id": n.recording_id, "title": n.title, "summary": n.summary, "status": n.status,
            "approvals": n.approvals, "lat": n.lat, "lng": n.lng, "place_confirmed": n.place_confirmed,
            "place": {"id": n.place.id, "slug": n.place.slug, "name_ar": n.place.name_ar} if n.place else None,
            "period_label": n.period_label, "year_from": n.year_from, "year_to": n.year_to, "themes": n.themes,
            "created_at": n.created_at.isoformat(), "verified_at": n.verified_at.isoformat() if n.verified_at else None}


def recording(r: Recording, full: bool = False) -> dict:
    d = {"id": r.id, "title": r.title, "status": r.status, "stage": r.stage, "error": r.error,
         "duration_s": r.duration_s, "speech_s": r.speech_s, "asr_model": r.asr_model,
         "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None, "lat": r.lat, "lng": r.lng,
         "created_at": r.created_at.isoformat(), "collector_id": r.collector_id,
         "narrator": {"id": r.narrator.id, "display_name": r.narrator.display_name},
         "node": node_brief(r.node) if r.node else None}
    if full:
        d |= {"stage_log": r.stage_log, "segments": [segment(s) for s in r.segments],
              "entities": [entity(e) for e in r.entities], "consent": consent(r.consent),
              "reviews": [{"reviewer_id": v.reviewer_id, "decision": v.decision, "comment": v.comment,
                           "created_at": v.created_at.isoformat()} for v in (r.node.reviews if r.node else [])]}
    return d
