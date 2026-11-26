"""Central configuration, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass

try:  # optional: load a local .env file during development
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    db_path: str = os.path.join(BASE_DIR, "instance", "finwise.db")
    seed_csv: str = os.path.join(BASE_DIR, "data", "transactions.csv")
    currency: str = "$"
    read_only: bool = False          # True = public demo: nobody can change data
    llm_mode: str = "auto"           # "auto" (use Claude if a key exists) or "off"
    llm_model: str = "claude-haiku-5-5"
    max_upload_bytes: int = 1_000_000
    debug: bool = False
    host: str = "127.0.0.1"
    port: int = 5000

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            db_path=os.environ.get("FINWISE_DB", cls.db_path),
            seed_csv=os.environ.get("FINWISE_SEED_CSV", cls.seed_csv),
            currency=os.environ.get("FINWISE_CURRENCY", "$")[:3],
            read_only=_flag("FINWISE_READ_ONLY"),
            llm_mode=os.environ.get("FINWISE_LLM", "auto").strip().lower(),
            llm_model=os.environ.get("FINWISE_MODEL", cls.llm_model),
            debug=_flag("FLASK_DEBUG"),
            host=os.environ.get("HOST", "127.0.0.1"),
            port=int(os.environ.get("PORT", "5000")),
        )
