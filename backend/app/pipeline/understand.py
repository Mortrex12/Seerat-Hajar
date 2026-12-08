"""Language understanding: places, people, local vocabulary, period, title and summary.

Two layers:
  1. Deterministic (always on): gazetteer + lexicon matching, period regexes.
  2. LLM (optional): ALLaM-7B-Instruct, in-process (Transformers) or behind an OpenAI-compatible
     endpoint — see llm.py. Adds people, events, unknown terms, a title and a summary.
If the LLM is unreachable the story still gets a draft from layer 1; reviewers fill the rest.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from . import llm
from .gazetteer import gazetteer, normalize_ar

log = logging.getLogger(__name__)

_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DECADES = {"العشرينات": 1920, "الثلاثينات": 1930, "الاربعينات": 1940, "الخمسينات": 1950, "الستينات": 1960,
            "السبعينات": 1970, "الثمانينات": 1980, "التسعينات": 1990}
_KIND_WEIGHT = {"city": 1.0, "oasis": 1.5}


@dataclass
class Understanding:
    title: str = ""
    summary: str = ""
    themes: list[str] = field(default_factory=list)
    period_label: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    primary_place: str | None = None  # slug
    entities: list[dict] = field(default_factory=list)
    llm_used: bool = False


def hijri_to_gregorian_year(h: int) -> int:
    return round(h * 0.970229 + 621.5643)


def detect_period(text: str) -> tuple[str | None, int | None, int | None]:
    t = normalize_ar(text.translate(_INDIC))
    years = []
    for m in re.finditer(r"(?<!\d)(1[3-4]\d\d|19\d\d|20[0-2]\d)(?!\d)(?:\s*(ه|م)(?!\w))?", t):
        y = int(m.group(1))
        suffix = m.group(2)
        if suffix == "م" or y >= 1900:
            years.append((y, f"{y}م"))
        elif 1300 <= y <= 1450:
            years.append((hijri_to_gregorian_year(y), f"{y}هـ"))
    if years:
        ys = sorted(y for y, _ in years)
        label = "، ".join(dict.fromkeys(lbl for _, lbl in years))
        return label, ys[0], ys[-1]
    for word, start in _DECADES.items():
        if word in t:
            return f"{word} (تقريباً {start}–{start + 9}م)", start, start + 9
    if "قبل النفط" in t or "قبل الزيت" in t or "قبل البترول" in t:
        return "قبل ظهور النفط", None, 1950
    return None, None, None


def rule_based(text: str) -> Understanding:
    g = gazetteer()
    u = Understanding()
    places = {p["slug"]: p for p in g.places}
    place_matches = g.find_places(text)
    best, best_score = None, 0.0
    for m in place_matches:
        p = places[m.ref]
        score = m.count * _KIND_WEIGHT.get(p["kind"], 2.0)
        if score > best_score or (score == best_score and best and m.positions[0] < best[1]):
            best, best_score = (m.ref, m.positions[0]), score
        u.entities.append({"kind": "place", "text": p["name_ar"], "normalized": p["name_ar"], "place_slug": m.ref,
                           "source": "gazetteer", "confidence": 0.9,
                           "note": f"ذُكر {m.count} مرة" if m.count > 1 else None})
    u.primary_place = best[0] if best else None

    terms = {t["term"]: t for t in g.terms}
    cats = []
    for m in g.find_terms(text):
        t = terms[m.ref]
        cats.append(t.get("category"))
        u.entities.append({"kind": "term", "text": t["term"], "normalized": t["term"], "term": t["term"],
                           "note": t["meaning_ar"], "source": "lexicon", "confidence": 0.8})
    u.themes = [c for c in dict.fromkeys(cats) if c]

    u.period_label, u.year_from, u.year_to = detect_period(text)
    if u.period_label:
        u.entities.append({"kind": "period", "text": u.period_label, "source": "rule", "confidence": 0.7})

    place_name = places[u.primary_place]["name_ar"] if u.primary_place else None
    u.title = f"رواية عن {place_name}" if place_name else "رواية من الأحساء"
    words = text.split()
    u.summary = " ".join(words[:45]) + ("…" if len(words) > 45 else "")
    return u


LLM_SYSTEM = (
    "أنت باحث في التراث الشفهي لمنطقة الأحساء ولهجتها. تُعطى تفريغاً لرواية شفهية لكبير سن باللهجة الحساوية. "
    "استخرج المعلومات بدقة ولا تختلق شيئاً غير موجود في النص. أجب بكائن JSON فقط."
)
LLM_USER = """التفريغ:
\"\"\"{text}\"\"\"

أعد JSON بهذا الشكل حرفياً:
{{"title": "عنوان قصير لا يتجاوز 8 كلمات",
  "summary": "ملخص بالعربية الفصحى في جملتين أو ثلاث",
  "themes": ["موضوعات مثل: نخيل، ماء، تجارة، بيت، حِرف، طعام، تعليم، مناسبات، سفر، طفولة"],
  "places": [{{"name": "اسم المكان كما ورد", "context": "ماذا حدث فيه"}}],
  "people": [{{"name": "اسم الشخص", "role": "صلته بالقصة"}}],
  "terms": [{{"term": "مفردة محلية حساوية", "meaning": "معناها بالفصحى"}}],
  "events": [{{"what": "الحدث", "when": "الزمن إن ذُكر"}}]}}"""


# ALLaM sometimes separates JSON fields with the Arabic comma "،" instead of ",".
_AR_COMMA_DELIM = re.compile(r'(?<=["\]\}\d])(\s*)،(?=\s*["\{\[])')


def _extract_json(content: str) -> dict:
    content = content.strip()
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        raise ValueError("no JSON object in LLM output")
    raw = m.group(0)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return json.loads(_AR_COMMA_DELIM.sub(r"\1,", raw))


def _split_list(items) -> list[str]:
    """["نخيل، ماء"] or "نخيل، ماء" -> ["نخيل", "ماء"]."""
    if isinstance(items, str):
        items = [items]
    out = []
    for it in items or []:
        out += [x.strip() for x in re.split(r"[،,]", str(it)) if x.strip()]
    return out


def call_llm(text: str) -> dict | None:
    reply = llm.chat([{"role": "system", "content": LLM_SYSTEM},
                      {"role": "user", "content": LLM_USER.format(text=text[:6000])}])
    if reply is None:
        return None
    try:
        return _extract_json(reply)
    except Exception as e:  # noqa: BLE001 — malformed output: keep the rule-based draft
        log.warning("LLM returned unparsable output: %s", e)
        return None


def merge_llm(u: Understanding, data: dict) -> Understanding:
    g = gazetteer()
    known = {e.get("place_slug") for e in u.entities if e["kind"] == "place"}
    if data.get("title"):
        u.title = str(data["title"])[:200]
    if data.get("summary"):
        u.summary = str(data["summary"])
    themes: dict[str, str] = {}
    for t in [*u.themes, *_split_list(data.get("themes"))]:
        themes.setdefault(re.sub(r"^ال", "", normalize_ar(t)), t)  # نخيل == النخيل
    u.themes = list(themes.values())[:8]
    for p in data.get("places", []) or []:
        name = str(p.get("name", "")).strip()
        if not name:
            continue
        matches = g.find_places(name)
        slug = matches[0].ref if matches else None
        if slug and slug in known:
            continue
        u.entities.append({"kind": "place", "text": name, "normalized": name, "place_slug": slug,
                           "note": p.get("context"), "source": "llm", "confidence": 0.6 if slug else 0.4})
        if slug:
            known.add(slug)
            if not u.primary_place:
                u.primary_place = slug
    for p in data.get("people", []) or []:
        if p.get("name"):
            u.entities.append({"kind": "person", "text": str(p["name"]), "note": p.get("role"), "source": "llm",
                               "confidence": 0.6})
    known_terms = {normalize_ar(e["text"]) for e in u.entities if e["kind"] == "term"}
    for t in data.get("terms", []) or []:
        term = str(t.get("term", "")).strip()
        if term and normalize_ar(term) not in known_terms:
            u.entities.append({"kind": "term", "text": term, "note": t.get("meaning"), "source": "llm",
                               "confidence": 0.5})
    for ev in data.get("events", []) or []:
        if ev.get("what"):
            u.entities.append({"kind": "event", "text": str(ev["what"])[:200], "note": ev.get("when"),
                               "source": "llm", "confidence": 0.5})
    u.llm_used = True
    return u


def understand(text: str) -> Understanding:
    u = rule_based(text)
    data = call_llm(text) if text.strip() else None
    return merge_llm(u, data) if data else u
