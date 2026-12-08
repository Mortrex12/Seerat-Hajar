"""Places (gazetteer), opening prompts and the Hasawi lexicon."""
import math
import random
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serialize
from ..db import get_db
from ..models import LexiconTerm, Place, Prompt, User
from ..pipeline.gazetteer import reload_gazetteer
from ..security import current_user, require_role

router = APIRouter(tags=["catalog"])


def haversine_km(lat1, lng1, lat2, lng2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def refresh_gazetteer(db: Session) -> None:
    places = [{"slug": p.slug, "name_ar": p.name_ar, "kind": p.kind, "aliases": p.aliases or []}
              for p in db.scalars(select(Place))]
    terms = [{"term": t.term, "variants": t.variants or [], "meaning_ar": t.meaning_ar, "category": t.category}
             for t in db.scalars(select(LexiconTerm).where(LexiconTerm.status == "approved"))]
    reload_gazetteer(places, terms)


@router.get("/places")
def list_places(db: Session = Depends(get_db)):
    return [serialize.place(p) for p in db.scalars(select(Place).order_by(Place.unesco_id.is_(None), Place.unesco_id, Place.id))]


@router.get("/places/nearest")
def nearest_place(lat: float, lng: float, db: Session = Depends(get_db)):
    places = list(db.scalars(select(Place)))
    ranked = sorted(places, key=lambda p: haversine_km(lat, lng, p.lat, p.lng))
    return [{**serialize.place(p), "distance_km": round(haversine_km(lat, lng, p.lat, p.lng), 2)} for p in ranked[:5]]


class PlaceIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]{2,80}$")
    name_ar: str
    name_en: str
    kind: str
    lat: float = Field(ge=24.0, le=27.0)
    lng: float = Field(ge=48.0, le=51.0)
    aliases: list[str] = []
    description_ar: str | None = None


@router.post("/places")
def add_place(body: PlaceIn, db: Session = Depends(get_db), _: User = Depends(require_role("admin", "reviewer"))):
    if db.scalar(select(Place).where(Place.slug == body.slug)):
        raise HTTPException(409, "المعرّف مستخدم")
    p = Place(**body.model_dump(), coord_precision="approximate")
    db.add(p)
    db.commit()
    refresh_gazetteer(db)
    return serialize.place(p)


@router.get("/prompts")
def prompts(lat: float | None = None, lng: float | None = None, limit: int = 6, db: Session = Depends(get_db)):
    """Opening questions: place-specific ones for places within 4 km first, then general ones."""
    all_prompts = list(db.scalars(select(Prompt)))
    places = {p.id: p for p in db.scalars(select(Place))}
    near, general = [], [p for p in all_prompts if p.place_id is None]
    if lat is not None and lng is not None:
        for pr in all_prompts:
            if pr.place_id and haversine_km(lat, lng, places[pr.place_id].lat, places[pr.place_id].lng) <= 4:
                near.append(pr)
    else:
        near = [p for p in all_prompts if p.place_id][:2]
    random.shuffle(general)
    chosen = (near + general)[:limit]
    return [{"id": p.id, "theme": p.theme, "text_ar": p.text_ar,
             "place": {"slug": places[p.place_id].slug, "name_ar": places[p.place_id].name_ar} if p.place_id else None}
            for p in chosen]


@router.get("/lexicon")
def lexicon(q: str | None = None, db: Session = Depends(get_db)):
    stmt = select(LexiconTerm).order_by(LexiconTerm.category, LexiconTerm.term)
    rows = list(db.scalars(stmt))
    if q:
        rx = re.compile(re.escape(q.strip()))
        rows = [t for t in rows if rx.search(t.term) or any(rx.search(v) for v in t.variants or [])]
    return [{"id": t.id, "term": t.term, "variants": t.variants, "meaning_ar": t.meaning_ar, "category": t.category,
             "status": t.status} for t in rows]


class TermIn(BaseModel):
    term: str = Field(min_length=2, max_length=80)
    meaning_ar: str = Field(min_length=2)
    variants: list[str] = []
    category: str | None = None


@router.post("/lexicon")
def propose_term(body: TermIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if db.scalar(select(LexiconTerm).where(LexiconTerm.term == body.term.strip())):
        raise HTTPException(409, "المفردة موجودة")
    status = "approved" if user.role in ("admin", "reviewer") else "proposed"
    t = LexiconTerm(term=body.term.strip(), meaning_ar=body.meaning_ar, variants=body.variants, category=body.category,
                    status=status, proposed_by_id=user.id)
    db.add(t)
    db.commit()
    if status == "approved":
        refresh_gazetteer(db)
    return {"id": t.id, "status": t.status}


@router.post("/lexicon/{term_id}/approve")
def approve_term(term_id: int, db: Session = Depends(get_db), _: User = Depends(require_role("admin", "reviewer"))):
    t = db.get(LexiconTerm, term_id)
    if t is None:
        raise HTTPException(404)
    t.status = "approved"
    db.commit()
    refresh_gazetteer(db)
    return {"id": t.id, "status": t.status}
