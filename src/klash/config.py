from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEMO_BASE_URL = "https://external-api.demo.kalshi.co/trade-api/v2"
PROD_BASE_URL = "https://external-api.kalshi.com/trade-api/v2"


@dataclass(frozen=True)
class Config:
    kalshi_env: str
    kalshi_key_id: str
    kalshi_private_key_path: Path
    anthropic_api_key: str
    db_path: Path

    @property
    def kalshi_base_url(self) -> str:
        return PROD_BASE_URL if self.kalshi_env == "prod" else DEMO_BASE_URL


def load_config(env_path: str | Path | None = None) -> Config:
    load_dotenv(dotenv_path=env_path, override=False)

    kalshi_env = os.environ.get("KALSHI_ENV", "demo").strip().lower()
    if kalshi_env not in ("demo", "prod"):
        raise ValueError(f"KALSHI_ENV must be 'demo' or 'prod', got {kalshi_env!r}")

    key_id = os.environ.get("KALSHI_KEY_ID", "")
    key_path = os.environ.get("KALSHI_PRIVATE_KEY_PATH", "")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "")
    db_path = os.environ.get("KLASH_DB_PATH", "./klash.db")

    return Config(
        kalshi_env=kalshi_env,
        kalshi_key_id=key_id,
        kalshi_private_key_path=Path(key_path) if key_path else Path(),
        anthropic_api_key=anthropic_key,
        db_path=Path(db_path),
    )
