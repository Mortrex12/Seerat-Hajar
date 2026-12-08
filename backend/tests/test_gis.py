"""Al-Ahsa Amana GIS import: offline build logic and the committed snapshot."""
import json

from app import gis_import
from app.pipeline.gazetteer import DATA, Gazetteer, load_seed_data, merge_gis
from app.pipeline.understand import rule_based


def _square(lng: float, lat: float, d: float = 0.01) -> dict:
    # clockwise outer ring, as ArcGIS returns it
    return {"rings": [[[lng, lat], [lng, lat + d], [lng + d, lat + d], [lng + d, lat], [lng, lat]]]}


def _feat(geom: dict, **attrs) -> dict:
    return {"attributes": attrs, "geometry": geom}


CURATED = [
    {"slug": "al-rifaa", "name_ar": "حي الرفعة", "kind": "quarter", "lat": 1.0, "lng": 1.0,
     "aliases": ["الرفعة"], "coord_precision": "approximate"},
    {"slug": "qasr-ibrahim", "name_ar": "قصر إبراهيم", "kind": "heritage", "lat": 25.37892, "lng": 49.58681,
     "aliases": ["قصر ابراهيم"], "coord_precision": "surveyed"},
]

RAW = {
    "municipalities": [_feat({"rings": [[[49.0, 25.0], [49.0, 26.0], [50.0, 26.0], [50.0, 25.0], [49.0, 25.0]]]},
                             NAME="بلدية الهفوف")],
    "districts": [
        _feat(_square(49.58, 25.37), NAME="الرفعة الشمالية", MUN="بلدية الهفوف"),
        _feat(_square(49.58, 25.36), NAME="الرفعة الجنوبية", MUN="بلدية الهفوف"),
        _feat(_square(49.70, 25.36), NAME="بلدة الطريبيل", MUN="بلدية العمران"),
        _feat(_square(49.60, 25.36), NAME="حي النخيل", MUN="بلدية الهفوف"),
        _feat(_square(49.70, 25.40), NAME="حي النخيل", MUN="بلدية الجفر"),
        _feat(_square(49.62, 25.30), NAME="الإسكان الأول", MUN="بلدية الهفوف"),
        _feat(_square(49.50, 25.30), NAME="الحمراء الأول", MUN="بلدية الهفوف"),
        _feat(_square(49.51, 25.30), NAME="الحمراء الثاني", MUN="بلدية الهفوف"),
    ],
    "sites": [
        _feat(_square(49.586, 25.378, 0.001), OBJECTID=1, ISHTERAT_LANDUSE=128, DESCRIPTION=" قصر ابراهيم"),
        _feat(_square(49.584, 25.376, 0.001), OBJECTID=2, ISHTERAT_LANDUSE=128, DESCRIPTION="بيت الملا/بيت البيعة"),
        _feat(_square(49.6, 25.4, 0.001), OBJECTID=3, ISHTERAT_LANDUSE=128, DESCRIPTION="به مبنى اثرى مهجور"),
        _feat(_square(48.9, 23.3, 0.001), OBJECTID=4, ISHTERAT_LANDUSE=128, DESCRIPTION="ام النصي أ"),
        _feat(_square(48.9, 23.31, 0.001), OBJECTID=5, ISHTERAT_LANDUSE=128, DESCRIPTION="ام النصي ب"),
    ],
}


def test_no_personal_fields_are_requested():
    fields = set(gis_import.PARCEL_FIELDS.split(","))
    assert not fields & {"OWNERNAME", "DEEDNUMBER", "LICENSENUMBER", "SUBDIVISIONPLANNAME_AR", "*"}


def test_build_groups_parts_and_links_curated_places():
    out = gis_import.build(RAW, CURATED)
    names = {p["name_ar"] for p in out["places"]}
    # the two halves of الرفعة become the curated al-rifaa, not a new place
    assert "al-rifaa" in out["updates"] and not any("الرفعة" in n for n in names)
    lat = out["updates"]["al-rifaa"]["lat"]
    assert 25.36 < lat < 25.38
    assert out["updates"]["al-rifaa"]["aliases_add"] == ["حي الرفعة"]
    # parts of one district and of one site are merged
    assert "حي الحمراء" in names and "ام النصي" in names
    # institutional districts and generic descriptions are dropped
    assert not any("الإسكان" in n or "مهجور" in n for n in names)
    # the curated UNESCO site is linked, not duplicated
    assert "qasr-ibrahim" in out["updates"] and "قصر ابراهيم" not in names


def test_build_alias_safety():
    out = gis_import.build(RAW, CURATED)
    by_name = {p["name_ar"]: p for p in out["places"]}
    assert "الطريبيل" in by_name["بلدة الطريبيل"]["aliases"]  # distinctive town name: bare form allowed
    nakheel = [p for n, p in by_name.items() if n.startswith("حي النخيل")]
    assert len(nakheel) == 2 and all("(" in p["name_ar"] for p in nakheel)  # same name, two municipalities
    assert all("النخيل" not in p["aliases"] for p in nakheel)  # everyday word: needs "حي"
    assert {"بيت الملا", "بيت البيعة"} <= set(by_name["بيت الملا/بيت البيعة"]["aliases"])
    assert len({p["slug"] for p in out["places"]}) == len(out["places"])


def test_merge_keeps_surveyed_coordinates():
    gis = {"updates": {"al-rifaa": {"lat": 25.37, "lng": 49.59, "aliases_add": ["حي الرفعة"]},
                       "qasr-ibrahim": {"lat": 0.0, "lng": 0.0, "aliases_add": []}},
           "places": [{"slug": "gis-x", "name_ar": "بلدة س", "aliases": ["بلدة س"]}]}
    merged = {p["slug"]: p for p in merge_gis(CURATED, gis)}
    assert merged["al-rifaa"]["lat"] == 25.37 and merged["al-rifaa"]["coord_precision"] == "gis"
    assert "حي الرفعة" in merged["al-rifaa"]["aliases"]
    assert merged["qasr-ibrahim"]["lat"] == 25.37892  # UNESCO survey wins
    assert "gis-x" in merged


def test_snapshot_is_valid_and_matches_stories():
    snap = json.loads((DATA / "places_gis.json").read_text("utf-8"))
    assert snap["_source"] and snap["places"]
    for p in snap["places"]:
        assert 22.0 < p["lat"] < 27.0 and 47.0 < p["lng"] < 51.0, p
        assert p["slug"].startswith("gis-") and p["aliases"]
    places, terms = load_seed_data()
    assert len({p["slug"] for p in places}) == len(places)
    g = Gazetteer(places, terms)
    found = {m.ref for m in g.find_places("كنا نروح من الطريبيل للبطالية وبعدين بلدة الطرف")}
    slugs = {p["slug"]: p["name_ar"] for p in places}
    assert {"بلدة الطريبيل", "بلدة البطالية", "بلدة الطرف"} <= {slugs[s] for s in found}
    # everyday words alone must not become places
    assert not g.find_places("جلسنا تحت النخيل في الطرف الثاني من البستان")


def test_curated_story_still_wins():
    u = rule_based("في الهفوف كنا نلعب جنب قصر خزام")
    assert u.primary_place == "qasr-khuzam"
