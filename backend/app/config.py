"""Application settings, read from environment variables or backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8-sig", extra="ignore")

    app_name: str = "Seerat Hajar API"
    environment: str = "development"  # development | production

    # Database. SQLite for local work; Postgres (hosted inside KSA) in production.
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'seerat_hajar.db').as_posix()}"

    # Auth
    jwt_secret: str = "dev-only-change-me-seerat-hajar-0000"
    jwt_expire_minutes: int = 60 * 24 * 7

    # Storage. Raw audio is encrypted at rest with this key (Fernet, base64 32 bytes).
    storage_dir: Path = BACKEND_DIR / "storage"
    audio_encryption_key: str = ""  # generated into storage/.audio.key in development if empty
    blob_read_write_token: str = ""  # Vercel Blob token in serverless/cloud deployments

    # Speech pipeline
    asr_backend: str = "auto"  # auto | faster_whisper | mock
    whisper_model: str = "large-v3-turbo"  # or a path to the LoRA-merged CTranslate2 model
    whisper_device: str = "auto"  # auto | cuda | cpu
    whisper_compute_type: str = "int8"
    mock_asr_text: str = ""  # mock backend only: text returned for the first chunk (demos/tests)
    denoise: bool = True
    vad_threshold: float = 0.5
    max_segment_seconds: float = 28.0  # Whisper works on <=30s windows

    # Language model for entity extraction: ALLaM-7B-Instruct (see app/pipeline/llm.py).
    llm_backend: str = "auto"  # auto | openai | transformers | off
    llm_model: str = "humain-ai/ALLaM-7B-Instruct-preview"  # HF id or local folder
    llm_max_new_tokens: int = 1024
    # openai backend: any OpenAI-compatible endpoint (vLLM, TGI...)
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_timeout_seconds: float = 120.0
    # transformers backend: load the model in this process
    llm_device: str = "auto"  # auto | cuda | cpu
    llm_quantization: str = "auto"  # auto (4-bit on GPUs < 16 GB) | none | 4bit | 8bit

    # Processing worker
    run_worker: bool = True
    worker_poll_seconds: float = 2.0

    # CORS for web dashboard / dev servers
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8081"

    # Gamification
    points_per_recording: int = 10
    points_per_review: int = 5
    points_per_verified_node: int = 20

    # Community verification: approvals needed before a node is "verified"
    approvals_to_verify: int = 2

    public_base_url: str = "http://localhost:8000"

    # The story shown to every visitor on the landing page (no accounts). Empty = newest story with public audio.
    featured_node_id: int | None = None

    # Local demo accounts only (python -m app.cli demo)
    demo_password: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
