"""Admin command line.

  python -m app.cli seed                         # places, lexicon, prompts (idempotent)
  python -m app.cli create-user EMAIL NAME ROLE  # prompts for a password; ROLE = admin | reviewer | ambassador
  python -m app.cli export-dataset OUT_DIR       # decrypted training clips + manifest (consented, corrected only)
  python -m app.cli demo                         # local demo accounts + 4 sample stories marked تجريبي
  python -m app.cli import-gis                   # refresh app/data/places_gis.json from the Al-Ahsa Amana GIS
"""
import getpass
import json
import sys
from pathlib import Path

from sqlalchemy import select

from .db import SessionLocal, init_db
from .models import Consent, LexiconTerm, Place, Prompt, Recording, User
from .pipeline.gazetteer import load_seed_data
from .security import hash_password


def seed() -> None:
    init_db()
    places, terms = load_seed_data()
    prompts = json.loads((Path(__file__).parent / "data" / "prompts.json").read_text("utf-8"))["prompts"]
    with SessionLocal() as db:
        existing = {p.slug: p for p in db.scalars(select(Place))}
        for p in places:
            fields = {k: p.get(k) for k in ("slug", "name_ar", "name_en", "kind", "lat", "lng", "aliases",
                                            "unesco_component", "unesco_id", "coord_precision", "description_ar")}
            if p["slug"] in existing:
                for k, v in fields.items():
                    setattr(existing[p["slug"]], k, v)
            else:
                db.add(Place(**fields))
        have_terms = {t.term for t in db.scalars(select(LexiconTerm))}
        for t in terms:
            if t["term"] not in have_terms:
                db.add(LexiconTerm(term=t["term"], variants=t.get("variants", []), meaning_ar=t["meaning_ar"],
                                   category=t.get("category"), status="approved"))
        db.flush()
        slugs = {p.slug: p.id for p in db.scalars(select(Place))}
        have_prompts = {pr.text_ar for pr in db.scalars(select(Prompt))}
        for pr in prompts:
            if pr["text_ar"] not in have_prompts:
                db.add(Prompt(place_id=slugs.get(pr["place"]) if pr["place"] else None, theme=pr["theme"],
                              text_ar=pr["text_ar"]))
        db.commit()
    print(f"seeded {len(places)} places, {len(terms)} terms, {len(prompts)} prompts")


def create_user(email: str, name: str, role: str, password: str | None = None) -> None:
    if role not in ("admin", "reviewer", "ambassador"):
        sys.exit("role must be admin | reviewer | ambassador")
    init_db()
    password = password or getpass.getpass("Password: ")
    if len(password) < 8:
        sys.exit("password must be at least 8 characters")
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == email.lower()))
        if u is None:
            u = User(email=email.lower(), name=name, role=role, password_hash=hash_password(password))
            db.add(u)
        else:
            u.name, u.role, u.password_hash = name, role, hash_password(password)
        db.commit()
    print(f"user {email} ({role}) ready")


def export_dataset(out_dir: str) -> None:
    from . import storage
    from .pipeline.audio import SAMPLE_RATE, read_wav, write_wav

    out = Path(out_dir)
    (out / "clips").mkdir(parents=True, exist_ok=True)
    n = 0
    with SessionLocal() as db, open(out / "manifest.jsonl", "w", encoding="utf-8") as mf:
        recs = db.scalars(select(Recording).join(Consent, Consent.id == Recording.consent_id).where(
            Consent.revoked_at.is_(None), Consent.allow_model_training.is_(True), Recording.status == "transcribed"))
        for r in recs:
            segs = [s for s in r.segments if s.text_corrected]
            if not segs or not r.clean_audio_path:
                continue
            with storage.decrypted_tempfile(r.clean_audio_path, ".wav") as wav:
                audio = read_wav(wav)
            for s in segs:
                clip = out / "clips" / f"r{r.id}_s{s.idx}.wav"
                write_wav(clip, audio[int(s.start_s * SAMPLE_RATE): int(s.end_s * SAMPLE_RATE)])
                mf.write(json.dumps({"audio": f"clips/{clip.name}", "text": s.text_corrected,
                                     "speaker": f"narrator-{r.narrator_id}", "duration": round(s.end_s - s.start_s, 2)},
                                    ensure_ascii=False) + "\n")
                n += 1
    print(f"exported {n} clips to {out} — this folder holds decrypted voice data: keep it on encrypted storage")


DEMO_STORIES = [
    ("suq-al-qaysariyah", "صباحات القيصرية", "1955", ["تجارة", "طفولة"],
     ["كنا يهال نروح مع أبوي للقيصرية بعد صلاة الفجر، والدكاكين تفتح وحدة ورا وحدة.",
      "أبوي كان يبيع التمر الخلاص، وأنا أشيل القفة وراه.", "سنة 1375 كان السوق مليان ناس من القرى."]),
    ("qasr-sahood", "عند سور صاهود", "الستينات", ["مكان", "طفولة"],
     ["في الستينات كنا نلعب جنب سور قصر صاهود في المبرز.", "الكبار يقولون لنا لا تبعدون عن السور وقت المغرب."]),
    ("jabal-al-qarah", "فخّار القارة", None, ["حِرف"],
     ["جدي كان يشتغل الفخار في القارة، يجيب الطين ويدقه بيده.", "كنا نبرد الماي في الجحلة اللي يسويها."]),
    ("jawatha-mosque", "الطريق إلى جواثا", None, ["مكان", "سفر"],
     ["كنا نروح لمسجد جواثا على الحمير من الكلابية.", "الطريق كله نخل وعيون."]),
]


def demo() -> None:
    """Local demo data, clearly labelled تجريبي. Never run against production."""
    import os
    from datetime import datetime, timezone

    from .config import get_settings
    from .models import Narrator, Node, Segment

    if get_settings().environment == "production":
        sys.exit("demo data is for local development only")
    seed()
    pw = os.environ.get("DEMO_PASSWORD") or get_settings().demo_password
    if not pw:
        sys.exit("set DEMO_PASSWORD in backend/.env")
    for email, name, role in [("demo-admin@seerat-hajar.test", "مشرف الهيئة (تجريبي)", "admin"),
                              ("demo-reviewer@seerat-hajar.test", "مراجع (تجريبي)", "reviewer"),
                              ("demo-ambassador@seerat-hajar.test", "سارة (تجريبي)", "ambassador")]:
        create_user(email, name, role, pw)
    with SessionLocal() as db:
        amb = db.scalar(select(User).where(User.email == "demo-ambassador@seerat-hajar.test"))
        if db.scalar(select(Narrator).where(Narrator.created_by_id == amb.id)):
            print("demo stories already present")
            return
        nar = Narrator(display_name="الجد أبو محمد (تجريبي)", birth_year=1942, relation_to_collector="جد", created_by_id=amb.id)
        db.add(nar)
        db.flush()
        c = Consent(narrator_id=nar.id, collector_id=amb.id, form_version="1.0", witness_name="أم محمد",
                    allow_public_text=True, allow_public_name=True, allow_model_training=True)
        db.add(c)
        db.flush()
        places = {p.slug: p for p in db.scalars(select(Place))}
        from .pipeline.understand import detect_period

        for i, (slug, title, period, themes, lines) in enumerate(DEMO_STORIES):
            p = places[slug]
            r = Recording(narrator_id=nar.id, collector_id=amb.id, consent_id=c.id, title=title, audio_path="",
                          status="transcribed", stage="done", duration_s=60.0 * (i + 2), speech_s=50.0 * (i + 2),
                          asr_model="demo", stage_log=[])
            t = 0.0
            for j, line in enumerate(lines):
                r.segments.append(Segment(idx=j, start_s=t, end_s=t + 9, text_asr=line))
                t += 10
            db.add(r)
            db.flush()
            label, y0, y1 = detect_period(" ".join(lines))
            verified = i < 3
            db.add(Node(recording_id=r.id, title=f"{title} (تجريبي)", summary=" ".join(lines)[:200], place_id=p.id,
                        lat=p.lat, lng=p.lng, place_confirmed=verified, themes=themes, period_label=label,
                        year_from=y0, year_to=y1, status="verified" if verified else "in_review",
                        approvals=2 if verified else 0,
                        verified_at=datetime.now(timezone.utc) if verified else None))
        amb.points = 70
        db.commit()
    print("demo data created (password from DEMO_PASSWORD)")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    cmd = args[0]
    if cmd == "seed":
        seed()
    elif cmd == "create-user" and len(args) == 4:
        create_user(args[1], args[2], args[3])
    elif cmd == "demo":
        demo()
    elif cmd == "export-dataset" and len(args) == 2:
        export_dataset(args[1])
    elif cmd == "import-gis":
        from .gis_import import run

        run()
    else:
        sys.exit(__doc__)
