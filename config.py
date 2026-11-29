from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _env_int(name: str, default: int | None = None) -> int | None:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name, "").strip().replace(",", ".")
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    bot_token: str
    owner_id: int | None = None
    proxy_url: str | None = None
    batch_size: int = 10
    message_delay: float = 1.2
    request_delay: float = 0.9
    max_pages: int = 6
    site_timeout: int = 15
    max_site_bytes: int = 2_500_000

    @property
    def is_configured(self) -> bool:
        return bool(self.bot_token)


def load_settings() -> Settings:
    return Settings(
        bot_token=os.getenv("BOT_TOKEN", "").strip(),
        owner_id=_env_int("OWNER_ID"),
        proxy_url=os.getenv("PROXY_URL", "").strip() or None,
        batch_size=max(1, _env_int("BATCH_SIZE", 10) or 10),
        message_delay=max(0.0, _env_float("MESSAGE_DELAY", 1.2)),
        request_delay=max(0.0, _env_float("REQUEST_DELAY", 0.9)),
        max_pages=max(1, _env_int("MAX_PAGES", 6) or 6),
        site_timeout=max(5, _env_int("SITE_TIMEOUT", 15) or 15),
        max_site_bytes=max(200_000, _env_int("MAX_SITE_BYTES", 2_500_000) or 2_500_000),
    )
