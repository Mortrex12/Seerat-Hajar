"""End to end: ambassador records grandfather -> pipeline -> community review -> public map -> withdrawal."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.cli import create_user
from app.config import get_settings
from app.main import app
from app.pipeline.worker import run_once

from .conftest import FIXTURES


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def register(client, email, name="سفير"):
    r = client.post("/api/auth/register", json={"name": name, "email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def login(client, email):
    r = client.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_full_flow(client):
    sara = register(client, "sara@example.test", "سارة")
    ali = register(client, "ali@example.test", "علي")
    noor = register(client, "noor@example.test", "نور")
    create_user("admin@example.test", "مشرف الهيئة", "admin", "password123")
    admin = login(client, "admin@example.test")

    assert client.post("/api/auth/register", json={"name": "صغير", "email": "kid@example.test",
                                                    "password": "password123", "is_minor": True}).status_code == 400

    # narrator + consent
    nar = client.post("/api/narrators", json={"display_name": "الجد أبو محمد", "birth_year": 1945,
                                               "hometown_slug": "al-hofuf", "relation_to_collector": "جد"}, headers=sara).json()
    with open(FIXTURES / "story.m4a", "rb") as f:
        r = client.post("/api/recordings", headers=sara, data={"narrator_id": nar["id"]},
                        files={"file": ("story.m4a", f, "audio/mp4")})
    assert r.status_code == 409  # no consent yet

    c = client.post(f"/api/narrators/{nar['id']}/consents", headers=sara, data={
        "witness_name": "أم محمد", "witness_relation": "زوجة", "confirm_read_aloud": "true",
        "allow_public_text": "true", "allow_public_audio": "true", "allow_model_training": "true"})
    assert c.status_code == 200, c.text

    prompts = client.get("/api/prompts", params={"lat": 25.3765, "lng": 49.589}).json()
    assert prompts and prompts[0]["place"]["slug"] == "suq-al-qaysariyah"

    with open(FIXTURES / "story.m4a", "rb") as f:
        r = client.post("/api/recordings", headers=sara, data={"narrator_id": nar["id"], "lat": "25.38", "lng": "49.58"},
                        files={"file": ("story.m4a", f, "audio/mp4")})
    assert r.status_code == 200, r.text
    rec_id = r.json()["id"]

    # raw audio is encrypted at rest
    stored = list(Path(get_settings().storage_dir, "raw").glob("*.enc"))
    assert stored and b"ftyp" not in stored[0].read_bytes()[:64]

    assert run_once() is True
    rec = client.get(f"/api/recordings/{rec_id}", headers=sara).json()
    assert rec["status"] == "transcribed", rec["error"]
    assert [s["stage"] for s in rec["stage_log"]] == ["clean", "vad", "asr", "understand"]
    vad_info = rec["stage_log"][1]["info"]
    assert vad_info["method"] == "silero" and vad_info["silence_removed_s"] > 2
    node = rec["node"]
    assert node["status"] == "in_review"
    assert node["place"]["slug"] == "suq-al-qaysariyah"
    assert node["year_from"] == 1956
    kinds = {e["kind"] for e in rec["entities"]}
    assert {"place", "term", "period"} <= kinds

    # collector hears audio; strangers can't before verification
    assert client.get(f"/api/recordings/{rec_id}/audio", headers=sara).status_code == 200
    assert client.get(f"/api/recordings/{rec_id}/audio").status_code == 403

    # community review
    assert client.post(f"/api/nodes/{node['id']}/review", headers=sara, json={"decision": "approve"}).status_code == 403
    q = client.get("/api/review/queue", headers=ali).json()
    assert [n["id"] for n in q] == [node["id"]]
    detail = client.get(f"/api/nodes/{node['id']}", headers=ali).json()
    assert detail["recording"]["narrator"]["display_name"] == "راوٍ من الأحساء"  # name not consented
    seg = detail["recording"]["segments"][0]
    fixed = client.patch(f"/api/segments/{seg['id']}", headers=ali, json={"text": seg["text"] + " (مصحح)"})
    assert fixed.json()["text_corrected"].endswith("(مصحح)")
    r = client.post(f"/api/nodes/{node['id']}/review", headers=ali, json={"decision": "approve"})
    assert r.status_code == 400  # place not confirmed yet
    client.patch(f"/api/nodes/{node['id']}", headers=ali, json={"confirm_place": True, "title": "صباح القيصرية"})
    assert client.post(f"/api/nodes/{node['id']}/review", headers=ali, json={"decision": "approve"}).json()["status"] == "in_review"
    assert client.post(f"/api/nodes/{node['id']}/review", headers=ali, json={"decision": "approve"}).status_code == 409
    done = client.post(f"/api/nodes/{node['id']}/review", headers=noor, json={"decision": "approve"}).json()
    assert done["status"] == "verified"

    # public map + stats + points
    geo = client.get("/api/public/nodes.geojson").json()
    assert [f["id"] for f in geo["features"]] == [node["id"]]
    pub = client.get(f"/api/public/nodes/{node['id']}").json()
    assert pub["title"] == "صباح القيصرية" and pub["place"]["unesco_id"] == "1563-005"
    assert client.get(pub["audio_url"]).status_code == 200
    assert client.get("/api/public/stats").json()["verified_nodes"] == 1
    me = client.get("/api/auth/me", headers=sara).json()
    s = get_settings()
    assert me["points"] == s.points_per_recording + s.points_per_verified_node

    # institution exports
    assert client.get("/api/export/cidoc.jsonld", headers=ali).status_code == 403
    ld = client.get("/api/export/cidoc.jsonld", headers=admin).json()
    types = {g["@type"] for g in ld["@graph"]}
    assert {"crm:E53_Place", "crm:E33_Linguistic_Object", "crm:E7_Activity"} <= types
    manifest = client.get("/api/export/training-manifest.jsonl", headers=admin)
    assert manifest.status_code == 200 and "(مصحح)" in manifest.text
    stats = client.get("/api/dashboard/stats", headers=admin).json()
    assert stats["nodes"]["verified"] == 1 and "vad" in stats["stage_avg_seconds"]

    # landing page: the featured story and its audio are public, no account needed
    feat = client.get("/api/public/featured").json()
    assert feat["id"] == node["id"] and feat["place"]["slug"] == "suq-al-qaysariyah"
    audio = client.get(feat["audio_url"])
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg"

    # right to withdraw: everything disappears, audio files deleted
    w = client.post(f"/api/narrators/{nar['id']}/withdraw", headers=sara).json()
    assert w["withdrawn_recordings"] == 1
    assert client.get("/api/public/nodes.geojson").json()["features"] == []
    assert client.get("/api/public/featured").status_code == 404
    assert not list(Path(get_settings().storage_dir, "raw").glob("*.enc"))
    assert not list(Path(get_settings().storage_dir, "clean").glob("*.enc"))


def test_visitors_and_likes(client):
    base = client.get("/api/public/engagement").json()
    a, b = "visitor-aaaa-1111", "visitor-bbbb-2222"
    assert client.post("/api/public/visit", json={"visitor_id": a}).json()["visitors"] == base["visitors"] + 1
    assert client.post("/api/public/visit", json={"visitor_id": a}).json()["visitors"] == base["visitors"] + 1  # same browser
    r = client.post("/api/public/visit", json={"visitor_id": b}).json()
    assert r == {"visitors": base["visitors"] + 2, "likes": base["likes"], "liked": False}
    r = client.post("/api/public/like", json={"visitor_id": b, "liked": True}).json()
    assert r["likes"] == base["likes"] + 1 and r["liked"] is True
    assert client.post("/api/public/like", json={"visitor_id": b, "liked": True}).json()["likes"] == base["likes"] + 1
    assert client.post("/api/public/like", json={"visitor_id": b, "liked": False}).json()["likes"] == base["likes"]
    assert client.post("/api/public/visit", json={"visitor_id": "<script>"}).status_code == 422
