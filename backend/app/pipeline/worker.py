"""Background processing: upload -> clean -> VAD -> ASR -> understanding -> draft node.

Runs as a thread inside the API process (enough for a pilot). For scale, run
`python -m app.pipeline.worker` as separate processes on GPU machines with RUN_WORKER=false
on the API; the queue is the `recordings` table itself (status = 'uploaded'), claimed atomically.
"""
from __future__ import annotations

import logging
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal
from ..models import Entity, LexiconTerm, Node, Place, PointsEvent, Recording, Segment, User
from .. import storage
from . import audio as audio_mod
from . import vad as vad_mod
from .asr import get_asr
from .understand import understand

log = logging.getLogger(__name__)


class StageLog:
    def __init__(self, rec: Recording, db: Session):
        self.rec, self.db, self.entries = rec, db, []

    def run(self, stage: str, fn, info=None):
        self.rec.stage = stage
        self.db.commit()
        t0 = time.perf_counter()
        result = fn()
        entry = {"stage": stage, "seconds": round(time.perf_counter() - t0, 2)}
        extra = info(result) if info else None
        if extra:
            entry["info"] = extra
        self.entries.append(entry)
        self.rec.stage_log = list(self.entries)
        self.db.commit()
        return result


def award(db: Session, user_id: int, points: int, reason: str, ref: str) -> None:
    db.add(PointsEvent(user_id=user_id, points=points, reason=reason, ref=ref))
    db.execute(update(User).where(User.id == user_id).values(points=User.points + points))


def process_recording(db: Session, rec: Recording) -> None:
    s = get_settings()
    st = StageLog(rec, db)
    with tempfile.TemporaryDirectory(prefix="sh_proc_") as tmp:
        tmp = Path(tmp)
        clean = tmp / "clean.wav"

        def _clean():
            with storage.decrypted_tempfile(rec.audio_path, suffix=Path(rec.original_filename or "a.m4a").suffix) as raw:
                audio_mod.to_clean_wav(raw, clean, denoise=s.denoise)
            samples = audio_mod.read_wav(clean)
            rec.duration_s = round(samples.size / audio_mod.SAMPLE_RATE, 2)
            storage.delete_file(rec.clean_audio_path)  # reprocessing: drop the previous copy
            rec.clean_audio_path = storage.save_encrypted(clean.read_bytes(), "clean", ".wav")
            return samples

        samples = st.run("clean", _clean, lambda a: {"duration_s": rec.duration_s, "denoise": s.denoise})

        def _vad():
            chunks, method = vad_mod.detect(samples, threshold=s.vad_threshold, max_seconds=s.max_segment_seconds)
            rec.speech_s = round(sum(c.dur for c in chunks), 2)
            return chunks, method

        chunks, method = st.run("vad", _vad, lambda r: {
            "method": r[1], "chunks": len(r[0]), "speech_s": rec.speech_s,
            "silence_removed_s": round((rec.duration_s or 0) - (rec.speech_s or 0), 2),
            "regions": [[round(c.start, 2), round(c.end, 2)] for c in r[0]][:200],
        })

        asr = get_asr()
        rec.asr_model = asr.name
        segs = st.run("asr", lambda: asr.transcribe(samples, chunks), lambda r: {"segments": len(r), "model": asr.name})

        rec.segments.clear()
        for i, sg in enumerate(segs):
            rec.segments.append(Segment(idx=i, start_s=round(sg.start, 2), end_s=round(sg.end, 2), text_asr=sg.text,
                                        avg_logprob=sg.avg_logprob))
        db.flush()

        full_text = " ".join(sg.text for sg in segs)
        u = st.run("understand", lambda: understand(full_text), lambda u: {
            "entities": len(u.entities), "llm": u.llm_used, "place": u.primary_place})

        place_ids = {p.slug: p.id for p in db.scalars(select(Place))}
        term_ids = {t.term: t.id for t in db.scalars(select(LexiconTerm))}
        rec.entities.clear()
        for e in u.entities:
            rec.entities.append(Entity(
                kind=e["kind"], text=e["text"][:200], normalized=(e.get("normalized") or None),
                place_id=place_ids.get(e.get("place_slug") or ""), term_id=term_ids.get(e.get("term") or ""),
                note=e.get("note"), source=e["source"], confidence=e.get("confidence", 0.5)))

        place = db.scalar(select(Place).where(Place.slug == u.primary_place)) if u.primary_place else None
        node = rec.node or Node(recording_id=rec.id, title=u.title)
        node.title = rec.title or u.title
        node.summary = u.summary
        node.themes = u.themes
        node.period_label, node.year_from, node.year_to = u.period_label, u.year_from, u.year_to
        node.place_id = place.id if place else None
        node.lat = place.lat if place else rec.lat
        node.lng = place.lng if place else rec.lng
        node.place_confirmed = False
        node.status = "in_review"
        if rec.node is None:
            db.add(node)

    rec.status = "transcribed"
    rec.stage = "done"
    rec.error = None
    award(db, rec.collector_id, s.points_per_recording, "recording", f"recording:{rec.id}")
    db.commit()


def claim_next(db: Session) -> Recording | None:
    rid = db.scalar(select(Recording.id).where(Recording.status == "uploaded").order_by(Recording.id).limit(1))
    if rid is None:
        return None
    # atomic claim: only one worker can move uploaded -> processing
    res = db.execute(update(Recording).where(Recording.id == rid, Recording.status == "uploaded")
                     .values(status="processing", stage="queued", stage_log=[]))
    db.commit()
    return db.get(Recording, rid) if res.rowcount == 1 else None


def run_once() -> bool:
    db = SessionLocal()
    try:
        rec = claim_next(db)
        if rec is None:
            return False
        try:
            process_recording(db, rec)
            log.info("recording %s processed", rec.id)
        except Exception as e:  # noqa: BLE001
            log.exception("recording %s failed", rec.id)
            db.rollback()
            rec = db.get(Recording, rec.id)
            rec.status, rec.error = "failed", str(e)[:1000]
            db.commit()
        return True
    finally:
        db.close()


class Worker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="pipeline-worker")
        self._halt = threading.Event()

    def run(self):
        poll = get_settings().worker_poll_seconds
        while not self._halt.is_set():
            try:
                busy = run_once()
            except Exception:  # noqa: BLE001
                log.exception("worker loop error")
                busy = False
            if not busy:
                self._halt.wait(poll)

    def stop(self):
        self._halt.set()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from ..db import init_db

    init_db()
    log.info("standalone worker started %s", datetime.now(timezone.utc).isoformat())
    w = Worker()
    w.start()
    w.join()
