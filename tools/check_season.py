from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import load_settings  # noqa: E402
from models import SearchFilters  # noqa: E402
from niches import SEASON_NICHES  # noqa: E402
from search import LeadSearch  # noqa: E402
from site_audit import SiteAuditor  # noqa: E402
from yandex_maps import YandexMapsClient  # noqa: E402


class FakeBot:
    def __init__(self):
        self.messages = []

    async def send_message(self, chat_id, text, reply_markup=None):
        self.messages.append(text)


async def main() -> None:
    base = load_settings()
    settings = base.__class__(
        bot_token="42:TEST",
        batch_size=1,
        message_delay=0.05,
        request_delay=0.1,
        max_pages=1,
    )
    yandex = YandexMapsClient()
    auditor = SiteAuditor()
    bot = FakeBot()
    filters = SearchFilters(
        city="Казань",
        niches=list(SEASON_NICHES["winter"]),
        mode="no_site",
        season="winter",
    )
    run = LeadSearch(bot, 1, filters, settings, yandex, auditor)
    try:
        await run.start()
        for _ in range(1200):
            if run.paused or not run.running:
                break
            await asyncio.sleep(0.2)
        print("sent", run.sent, "paused", run.paused, "running", run.running, "niche", run.niche_index)
        for text in bot.messages[-3:]:
            print("\n---\n", text[:1200])
    finally:
        run.stop()
        await yandex.close()
        await auditor.close()


if __name__ == "__main__":
    asyncio.run(main())
