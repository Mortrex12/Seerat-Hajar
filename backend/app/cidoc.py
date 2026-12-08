"""CIDOC-CRM (ISO 21127, maintained by ICOM-CIDOC) export as JSON-LD.

Mapping of one cultural node:
  E7_Activity  "oral history recording session"      P14 carried out by -> E21 narrator, E21 collector
                                                     P7 took place at  -> E53 (where recorded)
                                                     P4 has time-span  -> E52 (recording date)
                                                     P94 has created   -> E33 transcript, E73 audio
  E33_Linguistic_Object (transcript)                 P72 has language  -> E56 Arabic (Hasawi dialect)
                                                     P67 refers to     -> E53 places, E21 people, E5 events, E55 terms
  E5_Event  "the narrated event"                     P7 took place at  -> E53 place, P4 -> E52 period
  E53_Place                                          P168 place is defined by -> WKT point
"""
from __future__ import annotations

from .config import get_settings
from .models import Node

CONTEXT = {
    "crm": "http://www.cidoc-crm.org/cidoc-crm/",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "label": "rdfs:label",
    "value": "crm:P190_has_symbolic_content",
}


def _base() -> str:
    return get_settings().public_base_url.rstrip("/") + "/id/"


def _place(p, base: str) -> dict:
    return {
        "@id": f"{base}place/{p.slug}",
        "@type": "crm:E53_Place",
        "label": p.name_ar,
        "crm:P1_is_identified_by": [{"@type": "crm:E41_Appellation", "value": p.name_en, "crm:P72_has_language": "en"}],
        "crm:P168_place_is_defined_by": {"@value": f"POINT({p.lng} {p.lat})", "@type": "http://www.opengis.net/ont/geosparql#wktLiteral"},
        **({"crm:P2_has_type": {"@type": "crm:E55_Type", "label": f"UNESCO WHS 1563 component {p.unesco_id}"}} if p.unesco_id else {}),
    }


def node_to_jsonld(node: Node, include_text: bool, include_narrator_name: bool) -> list[dict]:
    base = _base()
    rec = node.recording
    narrator = rec.narrator
    nid = f"{base}node/{node.id}"
    refs: list[dict] = []
    for e in rec.entities:
        if e.accepted is False:
            continue
        if e.kind == "place" and e.place is not None:
            refs.append({"@id": f"{base}place/{e.place.slug}"})
        elif e.kind == "person":
            refs.append({"@type": "crm:E21_Person", "label": e.text})
        elif e.kind == "term":
            refs.append({"@type": "crm:E55_Type", "label": e.text, "crm:P3_has_note": e.note or ""})
        elif e.kind == "event":
            refs.append({"@type": "crm:E5_Event", "label": e.text, "crm:P3_has_note": e.note or ""})

    narrated: dict = {"@id": f"{nid}/event", "@type": "crm:E5_Event", "label": node.title}
    if node.place is not None:
        narrated["crm:P7_took_place_at"] = {"@id": f"{base}place/{node.place.slug}"}
    if node.year_from or node.year_to:
        ts: dict = {"@type": "crm:E52_Time-Span", "label": node.period_label or ""}
        if node.year_from:
            ts["crm:P82a_begin_of_the_begin"] = {"@value": f"{node.year_from:04d}-01-01", "@type": "xsd:date"}
        if node.year_to:
            ts["crm:P82b_end_of_the_end"] = {"@value": f"{node.year_to:04d}-12-31", "@type": "xsd:date"}
        narrated["crm:P4_has_time-span"] = ts

    transcript: dict = {
        "@id": nid,
        "@type": "crm:E33_Linguistic_Object",
        "label": node.title,
        "crm:P2_has_type": {"@type": "crm:E55_Type", "label": "Verified Cultural Node (oral narrative)"},
        "crm:P72_has_language": {"@type": "crm:E56_Language", "label": "Arabic — Hasawi (Al-Ahsa) dialect"},
        "crm:P3_has_note": node.summary or "",
        "crm:P67_refers_to": [narrated, *refs],
    }
    if include_text:
        transcript["value"] = " ".join(s.text for s in rec.segments)

    session: dict = {
        "@id": f"{nid}/recording",
        "@type": "crm:E7_Activity",
        "crm:P2_has_type": {"@type": "crm:E55_Type", "label": "oral history recording"},
        "crm:P14_carried_out_by": [
            {"@id": f"{base}narrator/{narrator.id}", "@type": "crm:E21_Person",
             "label": narrator.display_name if include_narrator_name else "راوٍ (الاسم محجوب)",
             **({"crm:P98i_was_born": {"@type": "crm:E67_Birth", "crm:P4_has_time-span": {"label": str(narrator.birth_year)}}}
                if narrator.birth_year else {})},
        ],
        "crm:P94_has_created": [{"@id": nid}, {"@id": f"{nid}/audio", "@type": "crm:E73_Information_Object",
                                               "crm:P2_has_type": {"label": "audio recording"}}],
    }
    if rec.recorded_at:
        session["crm:P4_has_time-span"] = {"@type": "crm:E52_Time-Span",
                                           "crm:P82_at_some_time_within": rec.recorded_at.date().isoformat()}
    return [transcript, session]


def export_graph(nodes: list[Node], places: list, include_private: bool) -> dict:
    base = _base()
    graph = [_place(p, base) for p in places]
    for n in nodes:
        c = n.recording.consent
        graph.extend(node_to_jsonld(n, include_text=include_private or c.allow_public_text,
                                    include_narrator_name=include_private or c.allow_public_name))
    return {"@context": CONTEXT, "@graph": graph}
