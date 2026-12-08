"""Narrators (elders) and their consent. No recording can be uploaded without an active consent."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serialize, storage
from ..db import get_db
from ..models import Consent, Narrator, Node, Place, Recording, User
from ..security import audit, current_user

router = APIRouter(prefix="/narrators", tags=["narrators"])
CONSENT_FORM_VERSION = "1.0"
MAX_CONSENT_AUDIO = 15 * 1024 * 1024


class NarratorIn(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)
    birth_year: int | None = Field(default=None, ge=1900, le=2010)
    gender: str | None = Field(default=None, pattern="^(m|f)$")
    hometown_slug: str | None = None
    relation_to_collector: str | None = None


def _own_narrator(db: Session, narrator_id: int, user: User) -> Narrator:
    n = db.get(Narrator, narrator_id)
    if n is None:
        raise HTTPException(404, "الراوي غير موجود")
    if n.created_by_id != user.id and user.role != "admin":
        raise HTTPException(403, "هذا الراوي ليس من رواتك")
    return n


@router.get("")
def my_narrators(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.scalars(select(Narrator).where(Narrator.created_by_id == user.id).order_by(Narrator.id.desc()))
    return [serialize.narrator(n) for n in rows]


@router.post("")
def add_narrator(body: NarratorIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    hometown = None
    if body.hometown_slug:
        hometown = db.scalar(select(Place).where(Place.slug == body.hometown_slug))
    n = Narrator(display_name=body.display_name.strip(), birth_year=body.birth_year, gender=body.gender,
                 hometown_place_id=hometown.id if hometown else None,
                 relation_to_collector=body.relation_to_collector, created_by_id=user.id)
    db.add(n)
    db.commit()
    return serialize.narrator(n)


@router.post("/{narrator_id}/consents")
async def give_consent(
    narrator_id: int,
    witness_name: str = Form(..., min_length=2),
    witness_relation: str | None = Form(None),
    allow_archive: bool = Form(True),
    allow_public_text: bool = Form(False),
    allow_public_audio: bool = Form(False),
    allow_public_name: bool = Form(False),
    allow_model_training: bool = Form(False),
    confirm_read_aloud: bool = Form(...),
    spoken_consent: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Record consent. `confirm_read_aloud` = the form was read to the narrator in a family member's presence."""
    n = _own_narrator(db, narrator_id, user)
    if not confirm_read_aloud:
        raise HTTPException(400, "يجب قراءة نص الموافقة على الراوي بحضور شاهد من العائلة")
    if not allow_archive:
        raise HTTPException(400, "الحد الأدنى للموافقة هو حفظ الرواية في الأرشيف")
    path = None
    if spoken_consent is not None:
        data = await spoken_consent.read()
        if len(data) > MAX_CONSENT_AUDIO:
            raise HTTPException(413, "ملف الموافقة الصوتية كبير")
        if data:
            path = storage.save_encrypted(data, "consents", ".audio")
    for old in n.consents:  # a new consent supersedes previous ones
        if old.active:
            old.revoked_at = datetime.now(timezone.utc)
    c = Consent(narrator_id=n.id, collector_id=user.id, form_version=CONSENT_FORM_VERSION, witness_name=witness_name,
                witness_relation=witness_relation, allow_archive=True, allow_public_text=allow_public_text,
                allow_public_audio=allow_public_audio, allow_public_name=allow_public_name,
                allow_model_training=allow_model_training, spoken_consent_path=path)
    db.add(c)
    audit(db, user, "consent.create", f"narrator:{n.id}")
    db.commit()
    return serialize.consent(c)


@router.post("/{narrator_id}/withdraw")
def withdraw(narrator_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Right to withdraw (PDPL): revoke consent, unpublish every node and delete all audio of this narrator.
    Transcripts are deleted too; only an anonymous tombstone row remains for audit."""
    n = _own_narrator(db, narrator_id, user)
    now = datetime.now(timezone.utc)
    for c in n.consents:
        c.revoked_at = c.revoked_at or now
        storage.delete_file(c.spoken_consent_path)
        c.spoken_consent_path = None
    recs = list(db.scalars(select(Recording).where(Recording.narrator_id == n.id)))
    for r in recs:
        storage.delete_file(r.audio_path)
        storage.delete_file(r.clean_audio_path)
        r.audio_path, r.clean_audio_path = "", None
        r.status = "withdrawn"
        r.segments.clear()
        r.entities.clear()
        if r.node:
            r.node.status, r.node.summary, r.node.title = "withdrawn", None, "رواية مسحوبة"
    n.display_name = "راوٍ انسحب"
    audit(db, user, "consent.withdraw", f"narrator:{n.id}")
    db.commit()
    return {"withdrawn_recordings": len(recs)}


@router.get("/consent-form")
def consent_form():
    """Text read aloud to the narrator before recording (version-tracked)."""
    return {
        "version": CONSENT_FORM_VERSION,
        "text_ar": (
            "نحن نسجّل حكايتك عن الأحساء لحفظها للأجيال القادمة ضمن مشروع «سيرة هجر». "
            "التسجيل يُحفظ مشفّراً ولا يُنشر صوتك أو اسمك إلا إذا وافقت على ذلك صراحة. "
            "يمكنك التوقف في أي لحظة، ويمكنك أنت أو أحد أفراد عائلتك طلب حذف تسجيلاتك كلها في أي وقت. "
            "التراث الذي ترويه ملك عام للمجتمع، ولن يُستخدم صوتك في تقليد صوتك أو انتحال شخصيتك."
        ),
        "scopes": {
            "allow_archive": "حفظ الرواية في أرشيف التراث (إلزامي)",
            "allow_public_text": "نشر نص الحكاية على الخريطة العامة",
            "allow_public_audio": "إتاحة الاستماع إلى مقاطع من الصوت للعامة",
            "allow_public_name": "إظهار اسم الراوي",
            "allow_model_training": "استخدام التسجيل لتحسين نموذج فهم اللهجة الحساوية",
        },
    }
