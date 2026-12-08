"""Arabic normalization + gazetteer/lexicon matching (deterministic, always on).

Place detection is done primarily against a curated gazetteer, not left to the LLM: a known
list of Al-Ahsa places with coordinates gives exact pins; the LLM only adds candidates.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")


def normalize_ar(text: str) -> str:
    """Normalize for matching: strip diacritics/tatweel, unify alef/ya/ta-marbuta/hamza forms."""
    t = _DIACRITICS.sub("", text)
    t = re.sub("[إأآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# Arabic proclitics that may attach to a name: و ب ل ف ك + optional ال
_PREFIX = r"(?:^|(?<=\s))(?:[وفبلك]{0,2})"


def _pattern(alias: str) -> re.Pattern:
    a = normalize_ar(alias)
    # allow "ال" to be dropped after a proclitic ("بالقيصرية" / "في القيصرية" / "لقيصرية")
    if a.startswith("ال"):
        body = "(?:ال)?" + re.escape(a[2:])
    else:
        body = "(?:ال)?" + re.escape(a)
    return re.compile(_PREFIX + body + r"(?=\s|$)")


@dataclass
class Match:
    kind: str  # place | term
    text: str
    ref: str  # place slug or term
    count: int
    positions: list[int] = field(default_factory=list)


class Gazetteer:
    def __init__(self, places: list[dict], terms: list[dict]):
        self.places = places
        self.terms = terms
        self._place_pats = [(p["slug"], [_pattern(a) for a in {p["name_ar"], *p.get("aliases", [])}]) for p in places]
        self._term_pats = [(t["term"], [_pattern(v) for v in {t["term"], *t.get("variants", [])}]) for t in terms]

    def _scan(self, norm: str, pats, kind: str) -> list[Match]:
        found = []
        for ref, ps in pats:
            positions = sorted({m.start() for p in ps for m in p.finditer(norm)})
            if positions:
                surface = norm[positions[0]: positions[0] + 30].split(" ")
                found.append(Match(kind, " ".join(surface[:3]), ref, len(positions), positions))
        return found

    def find_places(self, text: str) -> list[Match]:
        return self._scan(normalize_ar(text), self._place_pats, "place")

    def find_terms(self, text: str) -> list[Match]:
        return self._scan(normalize_ar(text), self._term_pats, "term")


def merge_gis(places: list[dict], gis: dict) -> list[dict]:
    """Curated places first; the Amana GIS snapshot fixes their approximate coordinates and adds the rest."""
    out = []
    for p in places:
        u = gis.get("updates", {}).get(p["slug"])
        if u:
            p = {**p, "aliases": list(dict.fromkeys([*p.get("aliases", []), *u.get("aliases_add", [])]))}
            if p.get("coord_precision") != "surveyed":
                p.update(lat=u["lat"], lng=u["lng"], coord_precision="gis")
        out.append(p)
    known = {p["slug"] for p in out}
    return out + [p for p in gis.get("places", []) if p["slug"] not in known]


def load_seed_data() -> tuple[list[dict], list[dict]]:
    places = json.loads((DATA / "places.json").read_text("utf-8"))["places"]
    gis_file = DATA / "places_gis.json"
    if gis_file.exists():
        places = merge_gis(places, json.loads(gis_file.read_text("utf-8")))
    terms = json.loads((DATA / "lexicon.json").read_text("utf-8"))["terms"]
    return places, terms


_current: Gazetteer | None = None


def gazetteer() -> Gazetteer:
    global _current
    if _current is None:
        _current = Gazetteer(*load_seed_data())
    return _current


def reload_gazetteer(places: list[dict], terms: list[dict]) -> None:
    """Rebuild from the database (places/terms added by admins and reviewers)."""
    global _current
    _current = Gazetteer(places, terms)
