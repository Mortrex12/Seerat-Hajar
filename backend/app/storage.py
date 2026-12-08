"""Encrypted audio storage.

Voice is biometric data. Raw recordings and spoken consents are never written to disk in
the clear: every file is encrypted with Fernet (AES-128-CBC + HMAC-SHA256) before it is
stored, and decrypted only in memory or into a short-lived temp file for processing.
In production the key comes from a KMS/HSM via AUDIO_ENCRYPTION_KEY.
"""
import os
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet

from .config import get_settings


def _key() -> bytes:
    s = get_settings()
    if s.audio_encryption_key:
        return s.audio_encryption_key.encode()
    if s.environment == "production":
        raise RuntimeError("AUDIO_ENCRYPTION_KEY must be set in production")
    key_file = s.storage_dir / ".audio.key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if not key_file.exists():
        key_file.write_bytes(Fernet.generate_key())
    return key_file.read_bytes().strip()


def _fernet() -> Fernet:
    return Fernet(_key())


def _use_blob() -> bool:
    return bool(get_settings().blob_read_write_token or os.environ.get("BLOB_READ_WRITE_TOKEN"))


def save_encrypted(data: bytes, folder: str, suffix: str = "") -> str:
    """Encrypt and store bytes; returns a path relative to the storage root."""
    rel = Path(folder) / f"{uuid.uuid4().hex}{suffix}.enc"
    encrypted = _fernet().encrypt(data)
    if _use_blob():
        from vercel.blob import sync as blob

        blob.put_blob(rel.as_posix(), encrypted, access="private", allow_overwrite=True)
        return rel.as_posix()
    full = get_settings().storage_dir / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_bytes(encrypted)
    return rel.as_posix()


def read_decrypted(rel_path: str) -> bytes:
    if _use_blob():
        from vercel.blob import sync as blob

        return _fernet().decrypt(blob.get_blob(rel_path, access="private").body)
    return _fernet().decrypt((get_settings().storage_dir / rel_path).read_bytes())


def delete_file(rel_path: str | None) -> None:
    if not rel_path:
        return
    if _use_blob():
        from vercel.blob import sync as blob

        blob.delete_blob(rel_path)
    else:
        (get_settings().storage_dir / rel_path).unlink(missing_ok=True)


@contextmanager
def decrypted_tempfile(rel_path: str, suffix: str = ""):
    """Yield a temp file holding the decrypted audio; it is deleted on exit."""
    fd, name = tempfile.mkstemp(suffix=suffix, prefix="sh_")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(read_decrypted(rel_path))
        yield Path(name)
    finally:
        Path(name).unlink(missing_ok=True)
