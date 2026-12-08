from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serialize, storage
from ..db import get_db
from ..models import Consent, Narrator, Recording, User
from ..pipeline.audio import to_stream_bytes
from ..security import audit, current_user, current_user_optional, require_role

router = APIRouter(prefix="/recordings", tags=["recordings"])
MAX_UPLOAD = 300 * 1024 * 1024  # ~ 2h of AAC at 256 kbps
ALLOWED = {".m4a", ".mp4", ".aac", ".wav", ".mp3", ".ogg", ".opus", ".webm", ".amr", ".3gp", ".caf", ".flac"}


@router.post("")
async def upload(
    file: UploadFile = File(...),
    narrator_id: int = Form(...),
    title: str | None = Form(None),
    prompt_id: int | None = Form(None),
    lat: float | None = Form(None),
    lng: float | None = Form(None),
    recorded_at: datetime | None = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    narrator = db.get(Narrator, narrator_id)
    if narrator is None or (narrator.created_by_id != user.id and user.role != "admin"):
        raise HTTPException(404, "الراوي غير موجود")
    consent = db.scalar(select(Consent).where(Consent.narrator_id == narrator.id, Consent.revoked_at.is_(None))
                        .order_by(Consent.id.desc()))
    if consent is None:
        raise HTTPException(409, "لا توجد موافقة سارية من الراوي — سجّل الموافقة أولاً")
    name = file.filename or "recording.m4a"
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED:
        raise HTTPException(415, f"صيغة غير مدعومة: {ext}")
    data = await file.read()
    if not data:
        raise HTTPException(400, "الملف فارغ")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "الملف أكبر من الحد المسموح")
    rec = Recording(narrator_id=narrator.id, collector_id=user.id, consent_id=consent.id, title=title,
                    prompt_id=prompt_id, original_filename=name[:200],
                    audio_path=storage.save_encrypted(data, "raw", ext), lat=lat, lng=lng, recorded_at=recorded_at,
                    status="uploaded")
    db.add(rec)
    db.commit()
    return serialize.recording(rec)


@router.get("")
def list_recordings(mine: bool = True, status: str | None = None, db: Session = Depends(get_db),
                    user: User = Depends(current_user)):
    stmt = select(Recording).order_by(Recording.id.desc()).limit(500)
    if mine or user.role == "ambassador":
        stmt = stmt.where(Recording.collector_id == user.id)
    if status:
        stmt = stmt.where(Recording.status == status)
    return [serialize.recording(r) for r in db.scalars(stmt)]


def is_trusted(rec: Recording, user: User) -> bool:
    return rec.collector_id == user.id or user.role in ("reviewer", "admin")


def can_see(rec: Recording, user: User | None) -> bool:
    """Community members (other ambassadors) may review a story only if the family allowed its text to be public."""
    if user is None:
        return False
    if is_trusted(rec, user):
        return True
    return rec.status == "transcribed" and rec.consent.active and rec.consent.allow_public_text


def recording_view(rec: Recording, user: User) -> dict:
    d = serialize.recording(rec, full=True)
    if not is_trusted(rec, user) and not rec.consent.allow_public_name:
        d["narrator"]["display_name"] = "راوٍ من الأحساء"
    return d


@router.get("/{rec_id}")
def get_recording(rec_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    rec = db.get(Recording, rec_id)
    if rec is None or not can_see(rec, user):
        raise HTTPException(404)
    return recording_view(rec, user)


@router.get("/{rec_id}/audio")
def audio(rec_id: int, start: float | None = None, end: float | None = None, db: Session = Depends(get_db),
          user: User | None = Depends(current_user_optional)):
    """Cleaned audio as MP3. Collector/reviewers always; public only with consent and a verified node."""
    rec = db.get(Recording, rec_id)
    if rec is None or not rec.clean_audio_path:
        raise HTTPException(404)
    public_ok = rec.consent.allow_public_audio and rec.consent.active and rec.node and rec.node.status == "verified"
    if not (public_ok or (user and (user.id == rec.collector_id or user.role in ("reviewer", "admin")))):
        raise HTTPException(403, "الاستماع غير متاح لهذا التسجيل")
    if user and not public_ok:
        audit(db, user, "audio.listen", f"recording:{rec.id}")
        db.commit()
    with storage.decrypted_tempfile(rec.clean_audio_path, ".wav") as wav:
        if start is not None or end is not None:
            from ..pipeline.audio import read_wav, write_wav, SAMPLE_RATE
            a = read_wav(wav)
            s = int(max(0.0, start or 0) * SAMPLE_RATE)
            e = int((end if end is not None else a.size / SAMPLE_RATE) * SAMPLE_RATE)
            write_wav(wav, a[s:e])
        data, mime = to_stream_bytes(wav)
    return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=300"})


@router.post("/{rec_id}/reprocess")
def reprocess(rec_id: int, db: Session = Depends(get_db), _: User = Depends(require_role("admin"))):
    rec = db.get(Recording, rec_id)
    if rec is None or rec.status == "withdrawn":
        raise HTTPException(404)
    rec.status, rec.stage, rec.error = "uploaded", None, None
    db.commit()
    return {"ok": True}
