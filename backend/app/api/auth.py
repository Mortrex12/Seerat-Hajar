from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import serialize
from ..db import get_db
from ..models import User
from ..security import create_token, current_user, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)
    is_minor: bool = False
    guardian_name: str | None = None


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/register")
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if body.is_minor and not (body.guardian_name or "").strip():
        raise HTTPException(400, "المستخدم دون 18 سنة يحتاج موافقة ولي الأمر (اسم ولي الأمر)")
    email = body.email.strip().lower()
    if db.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise HTTPException(409, "البريد مسجّل مسبقاً")
    u = User(name=body.name.strip(), email=email, password_hash=hash_password(body.password), role="ambassador",
             is_minor=body.is_minor, guardian_name=body.guardian_name)
    db.add(u)
    db.commit()
    return {"token": create_token(u), "user": serialize.user(u, private=True)}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if u is None or not verify_password(body.password, u.password_hash) or not u.is_active:
        raise HTTPException(401, "البريد أو كلمة المرور غير صحيحة")
    return {"token": create_token(u), "user": serialize.user(u, private=True)}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return serialize.user(user, private=True)
