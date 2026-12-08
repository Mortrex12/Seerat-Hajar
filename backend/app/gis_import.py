"""Import places from the Al-Ahsa Municipality GIS ("مستكشف الأحساء الجغرافي").

    python -m app.cli import-gis            # refreshes app/data/places_gis.json

The Amana publishes its geographic explorer as public ArcGIS services. We take three things from it:

  * towns (بلدة …) and districts (أحياء) with their municipality, pinned at the polygon centroid;
  * parcels whose official land use is "أثري سياحي" (128) or "معالم طبيعية" (122), pinned the same way;
  * better coordinates for curated places that so far only had approximate ones.

Only public, non-personal fields are requested. The parcel layer also holds owner names and deed numbers:
those are never queried. The output is a snapshot committed with the code, so the app needs no network.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import httpx

from .pipeline.gazetteer import normalize_ar

DATA = Path(__file__).resolve().parent / "data"
OUT = DATA / "places_gis.json"

ROOT = "https://gis-2025.alhasa.gov.sa/server/rest/services/AlhasaGeographicalExplorer"
MUNICIPALITIES = f"{ROOT}/Administrative/FeatureServer/4"
DISTRICTS = f"{ROOT}/Administrative/FeatureServer/3"
PARCELS = f"{ROOT}/AlhasaSubDivisionParcelS/MapServer/0"
VIEWER = ("https://gis-2026.alhasa.gov.sa/portal/apps/webappviewer/index.html"
          "?id=56d562327701419887f54d61407b1f31")

# Public descriptive fields only. Never add OWNERNAME, DEEDNUMBER or the other owner/licence fields.
PARCEL_FIELDS = "OBJECTID,ISHTERAT_LANDUSE,DESCRIPTION,PARCELNAME"
LANDUSE_HERITAGE, LANDUSE_NATURAL = 128, 122

# Curated places (places.json) that a GIS feature describes. The curated entry keeps its slug, name and
# aliases; it takes the GIS coordinates only while its own are approximate (UNESCO ones are never touched).
CURATED_LINKS = {
    "al-kut": [("district", "الكوت")],
    "al-rifaa": [("district", "الرفعة")],
    "al-naathil": [("district", "النعاثل")],
    "al-oyun-village": [("town", "العيون")],
    "jabal-al-qarah": [("site", "جبل القارة")],
    "qasr-ibrahim": [("site", "قصر ابراهيم")],
    "qasr-khuzam": [("site", "قصر خزام")],
    "qasr-sahood": [("site", "قصر صاهود")],
    "jawatha-mosque": [("site", "مسجد جواثا الاثري")],
}

# Parcel descriptions that are not the name of a place.
SITE_SKIP = {"قصر اثري", "به مبنى اثرى مهجور", "المجموعة العربية السعودية للثقافة",
             "مركز التواصل والحوار الحضارى"}

# Districts named after a person, an institution or a number: not something a narrator would say.
DISTRICT_SKIP = re.compile(r"اسكان|إسكان|مجمع|جامعه|جامعة|منسوبي|الدوائر|ارامكو|الصناعيه|الصناعية|المطار|المعلمين|"
                           r"المهندسين|الجامعيين|مدينه|مدينة|ضاحيه|ضاحية|نادي|الاتصالات|الإتصالات|الصحافة|الحزام|"
                           r"اللوجستي|الملك|الامير|الأمير|الإمام|الامام|الحي الاكاديمي|الحي الأكاديمي|المدينة الرياضية|"
                           r"الزراعية|العاصمة|^الحي ")

# Suffixes that split one place into parts (الرفعة الشمالية / الجنوبية, الحمراء الأول, الوزية الحي الثالث, ام النصي أ).
_PART = re.compile(r"\s+(?:ال)?(?:حي\s+)?(?:ال(?:شرقي|غربي|شمالي|جنوبي)[ةه]?|ال[أاإ]ول|الثاني|الثالث|الرابع|الخامس|"
                   r"السادس|السابع|الثامن|التاسع|العاشر|الحادي عشر|الثاني عشر|[أب])$")

# Everyday words: these names match only with "حي" / "بلدة" / "فريج" in front ("حي النخيل", not "النخيل").
COMMON_WORDS = {normalize_ar(w) for w in (
    "النخيل البساتين البستان الروضة الواحة الورود النسيم السلام الفتح العليا الندى النور الصفا الوادي الريان هجر "
    "الزهراء الزهرة الحمراء القدس الفردوس الياسمين النرجس الشروق الربيع المروج النزهة التعاون الخالدية المحمدية "
    "الدانة الجوهرة الدوحة الهدا التلال الركاز الفلوة الديرة السهلة الخزامى الثريا الروابي المنتزه العقيق المحار "
    "الاخاء البدور التمور الرفاع الخدود الشراع الصقور الريان القادسية اليرموك الأندلس غرناطة قرطبة اشبيلية احد بدر "
    "قباء اليمامة الفيصلية الفيصل الناصرية العزيزية الرابية الربوه الليمون المثلث الحوراء الواحة المركز المراح "
    "الشقيق القرين المقدام العقار الفضول الجبيل المشاتل المعامرة البدرية البندرية المطيرفي الغربي المسعودي الديوان "
    "الفنار الضباب المقابل النايفية السليمانية السلمانية العويمرية الجامور الرياض مثلث محاسن الحزم المزروع "
    "الامراء البصيرة الرفيعة الطرف الساباط الجرن").split()}

_TRANSLIT = {"ا": "a", "أ": "a", "إ": "i", "آ": "a", "ب": "b", "ت": "t", "ث": "th", "ج": "j", "ح": "h", "خ": "kh",
             "د": "d", "ذ": "dh", "ر": "r", "ز": "z", "س": "s", "ش": "sh", "ص": "s", "ض": "d", "ط": "t", "ظ": "z",
             "ع": "", "غ": "gh", "ف": "f", "ق": "q", "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h", "ة": "a",
             "و": "w", "ي": "y", "ى": "a", "ئ": "", "ؤ": "", "ء": "", " ": "-"}


def translit(name: str) -> str:
    """Rough Latin form for slugs and name_en (no standard romanisation; good enough to read)."""
    s = "".join(_TRANSLIT.get(c, "") for c in normalize_ar(name))
    s = re.sub(r"(^|-)al(?=[a-z]{2})", r"\g<1>al-", s)
    return re.sub(r"-+", "-", s).strip("-")


def _query(client: httpx.Client, layer: str, where: str, fields: str) -> list[dict]:
    """All features of a layer, in WGS84. The Amana's firewall rejects where=1=1, so callers use OBJECTID>0."""
    # No paging parameters on the first request: these layers reject resultOffset unless they need it.
    params = {"where": where, "outFields": fields, "returnGeometry": "true", "outSR": 4326,
              "geometryPrecision": 6, "f": "json"}
    out: list[dict] = []
    while True:
        r = client.get(f"{layer}/query", params=params)
        r.raise_for_status()
        data = r.json()
        if "error" in data:
            raise RuntimeError(f"{layer}: {data['error']}")
        out += data.get("features", [])
        if not data.get("exceededTransferLimit"):
            return out
        params = {**params, "resultOffset": len(out)}


def _area_sums(rings: list[list[list[float]]]) -> tuple[float, float, float]:
    """Signed shoelace sums (A, Cx·A, Cy·A) over all rings; holes cancel out."""
    a = cx = cy = 0.0
    for ring in rings:
        for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
            k = x0 * y1 - x1 * y0
            a += k
            cx += (x0 + x1) * k
            cy += (y0 + y1) * k
    return a / 2, cx / 6, cy / 6


def _centroid(geoms: list[dict]) -> tuple[float, float]:
    sums = [_area_sums(g["rings"]) for g in geoms if g and g.get("rings")]
    a = sum(s[0] for s in sums)
    if abs(a) < 1e-12:  # degenerate: fall back to the vertex mean
        pts = [p for g in geoms for ring in g["rings"] for p in ring]
        return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)
    return round(sum(s[2] for s in sums) / a, 5), round(sum(s[1] for s in sums) / a, 5)


def _inside(lat: float, lng: float, rings: list) -> bool:
    hit = False
    for ring in rings:
        for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
            if (y0 > lat) != (y1 > lat) and lng < x0 + (lat - y0) * (x1 - x0) / (y1 - y0):
                hit = not hit
    return hit


def _clean(name: str | None) -> str:
    return re.sub(r"\s+", " ", (name or "").replace("_", " ")).strip()


def _base(name: str) -> str:
    """Name without its part suffix, in its original spelling: "الرفعة الشمالية" -> "الرفعة"."""
    prev = None
    while prev != name:
        prev, name = name, _PART.sub("", name).strip()
    return name


def fetch() -> dict:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; seerat-hajar-gazetteer)"}
    with httpx.Client(headers=headers, timeout=120) as c:
        muns = _query(c, MUNICIPALITIES, "OBJECTID>0", "NAME")
        dists = _query(c, DISTRICTS, "OBJECTID>0", "NAME,MUN")
        sites = _query(c, PARCELS, f"ISHTERAT_LANDUSE IN ({LANDUSE_HERITAGE},{LANDUSE_NATURAL})", PARCEL_FIELDS)
    return {"municipalities": muns, "districts": dists, "sites": sites}


def build(raw: dict, curated: list[dict]) -> dict:
    muns = [(_clean(f["attributes"]["NAME"]).removeprefix("بلدية "), f["geometry"]["rings"])
            for f in raw["municipalities"] if f.get("geometry")]

    def municipality_of(lat: float, lng: float) -> str | None:
        return next((name for name, rings in muns if _inside(lat, lng, rings)), None)

    # --- towns and districts, grouped by (municipality, base name) ---
    groups: dict[tuple[str, str, str], list[dict]] = {}
    labels: dict[tuple[str, str, str], str] = {}
    for f in raw["districts"]:
        name = _clean(f["attributes"]["NAME"])
        mun = _clean(f["attributes"]["MUN"]).removeprefix("بلدية ")
        if not name or not f.get("geometry"):
            continue
        if name.startswith("بلدة "):
            kind, core = "town", name.removeprefix("بلدة ")
        else:
            kind, core = "district", re.sub(r"^حي\s+", "", name)
            if DISTRICT_SKIP.search(core) or DISTRICT_SKIP.search(name):
                continue
        base = _base(core)
        key = (kind, mun, normalize_ar(base))
        groups.setdefault(key, []).append(f["geometry"])
        # keep the shortest written form as the label (the base without its suffix, in original spelling)
        written = core if normalize_ar(core) == normalize_ar(base) else base
        if key not in labels or len(written) < len(labels[key]):
            labels[key] = written

    # --- heritage sites and natural landmarks, merged by name ---
    site_groups: dict[str, list[dict]] = {}
    site_kind: dict[str, int] = {}
    site_label: dict[str, str] = {}
    for f in raw["sites"]:
        a = f["attributes"]
        name = _clean(a.get("DESCRIPTION") or a.get("PARCELNAME"))
        if not name or name in SITE_SKIP or not f.get("geometry"):
            continue
        base = _base(name)  # "ام النصي أ" + "ام النصي ب" -> one site
        key = normalize_ar(base)
        site_groups.setdefault(key, []).append(f["geometry"])
        site_kind[key] = a["ISHTERAT_LANDUSE"]
        site_label[key] = base if normalize_ar(base) != normalize_ar(name) else name

    features: list[dict] = []
    for (kind, mun, key), geoms in groups.items():
        lat, lng = _centroid(geoms)
        label = labels[(kind, mun, key)]
        features.append({"source_kind": kind, "key": key, "label": label, "municipality": mun, "lat": lat, "lng": lng})
    for key, geoms in site_groups.items():
        lat, lng = _centroid(geoms)
        features.append({"source_kind": "site", "key": key, "label": site_label[key], "landuse": site_kind[key],
                         "municipality": municipality_of(lat, lng), "lat": lat, "lng": lng})

    # --- link to curated places ---
    by_key = {(f["source_kind"], f["key"]): f for f in features}
    updates, linked = {}, set()
    for slug, refs in CURATED_LINKS.items():
        hits = [by_key[(k, normalize_ar(n))] for k, n in refs if (k, normalize_ar(n)) in by_key]
        if not hits:
            continue
        h = hits[0]
        linked.update((x["source_kind"], x["key"]) for x in hits)
        prefix = {"town": "بلدة", "district": "حي", "site": None}[h["source_kind"]]
        updates[slug] = {"lat": h["lat"], "lng": h["lng"], "gis_name": h["label"], "municipality": h["municipality"],
                         "aliases_add": [f"{prefix} {h['label']}"] if prefix else []}

    curated_aliases = {normalize_ar(a) for p in curated for a in {p["name_ar"], *p.get("aliases", [])}}
    curated_aliases |= {normalize_ar(a) for u in updates.values() for a in u["aliases_add"]}

    places = []
    for f in features:
        if (f["source_kind"], f["key"]) in linked:
            continue
        label, mun = f["label"], f["municipality"]
        if f["source_kind"] == "town":
            kind, name = "village", f"بلدة {label}"
            aliases = [name, f"قرية {label}", label]
            desc = f"بلدة تتبع بلدية {mun}."
        elif f["source_kind"] == "district":
            kind, name = "quarter", f"حي {label}"
            aliases = [name, f"فريج {label}", label]
            desc = f"حي يتبع بلدية {mun}."
        else:
            natural = f["landuse"] == LANDUSE_NATURAL
            kind = "landmark" if natural or label.startswith("جبل") else (
                "heritage" if re.match(r"(قصر|مسجد|جامع|بيت|المدرسة|متحف|محطة)", label) else "archaeological")
            name = label
            # "بيت الملا/بيت البيعة" -> both names; "قصر اثري اجود بن زامل" -> also "قصر اجود بن زامل"
            parts = [x.strip() for x in label.split("/") if x.strip()]
            aliases = [label, *parts, *(re.sub(r"\s+(?:ال)?[اأ]ثري", "", x) for x in parts)]
            what = "معلم طبيعي" if natural else "موقع مصنّف أثرياً سياحياً"
            desc = f"{what} في سجل الأراضي لأمانة الأحساء" + (f"، ضمن بلدية {mun}." if mun else ".")
        places.append({"name_ar": name, "kind": kind, "lat": f["lat"], "lng": f["lng"], "aliases": aliases,
                       "municipality": mun, "description_ar": desc, "_bare": label})

    # A bare name ("الطرف" rather than "بلدة الطرف") is risky when it is an everyday word or belongs to a curated
    # place. When several GIS places share it, a town keeps it if it is the only town; otherwise nobody does.
    owners: dict[str, list[dict]] = {}
    for p in places:
        owners.setdefault(normalize_ar(p["_bare"]), []).append(p)
    names: dict[str, int] = {}
    for p in places:
        names[normalize_ar(p["name_ar"])] = names.get(normalize_ar(p["name_ar"]), 0) + 1
    seen_slugs = {p["slug"] for p in curated}
    for p in places:
        bare = normalize_ar(p.pop("_bare"))
        group = owners[bare]
        towns = [q for q in group if q["kind"] == "village"]
        owner = group[0] if len(group) == 1 else (towns[0] if len(towns) == 1 else None)
        keep_bare = p["kind"] in ("heritage", "archaeological", "landmark") or (
            owner is p and bare not in COMMON_WORDS and bare not in curated_aliases)
        p["aliases"] = [a for a in dict.fromkeys(p["aliases"]) if normalize_ar(a) not in curated_aliases
                        and (keep_bare or normalize_ar(a) != bare)]
        base_name = p["name_ar"]
        if names[normalize_ar(base_name)] > 1 and p["municipality"]:
            p["name_ar"] = f"{base_name} ({p['municipality']})"
        en = translit(base_name) or "place"
        slug, i = f"gis-{en}"[:76], 2
        while slug in seen_slugs:
            slug, i = f"gis-{en}"[:73] + f"-{i}", i + 1
        seen_slugs.add(slug)
        p.update(slug=slug, name_en=en.replace("-", " ").title(), coord_precision="gis",
                 unesco_component=False, unesco_id=None)
    places = [p for p in places if p["aliases"]]  # nothing left to match on
    places.sort(key=lambda p: (p["kind"], p["municipality"] or "", p["name_ar"]))

    return {
        "_source": ("أمانة الأحساء — مستكشف الأحساء الجغرافي (الإدارة العامة لنظم المعلومات الجغرافية والمرصد الحضري). "
                    f"{VIEWER}"),
        "_note": ("Generated by `python -m app.cli import-gis`. Coordinates are polygon centroids "
                  "(coord_precision = gis). Towns/districts from Administrative/FeatureServer/3; sites are parcels "
                  "with land use 128 (أثري سياحي) or 122 (معالم طبيعية). No owner or deed fields are read. "
                  "Confirm terms of use with the Amana before production use."),
        "_fetched": date.today().isoformat(),
        "updates": updates,
        "places": places,
    }


def run(out: Path = OUT) -> None:
    curated = json.loads((DATA / "places.json").read_text("utf-8"))["places"]
    result = build(fetch(), curated)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", "utf-8")
    kinds: dict[str, int] = {}
    for p in result["places"]:
        kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    print(f"wrote {out.name}: {len(result['places'])} places {kinds}, {len(result['updates'])} curated updates")
