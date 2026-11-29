from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import load_settings  # noqa: E402
from site_audit import SiteAuditor  # noqa: E402
from yandex_maps import YandexMapsClient  # noqa: E402


async def main() -> None:
    settings = load_settings()
    yandex = YandexMapsClient()
    auditor = SiteAuditor(timeout=settings.site_timeout, max_bytes=settings.max_site_bytes)

    try:
        for page in (0, 1):
            cards = await yandex.search_page("стоматология", "Казань", page)
            print(f"\nPAGE {page}: {len(cards)} карточек")
            for card in cards[:5]:
                print(f"  {card.id} | {card.name} | {card.categories} | {card.address}")

        cards = await yandex.search_page("стоматология", "Казань", 0)
        site_checked = 0
        for card in cards[:5]:
            org = await yandex.fetch_org(card)
            await asyncio.sleep(0.5)
            if not org:
                print(f"\nORG {card.name}: не удалось разобрать")
                continue
            print(
                f"\nORG {org.name}\n"
                f"  адрес: {org.address}\n"
                f"  телефоны: {org.phones}\n"
                f"  рейтинг: {org.rating} / {org.reviews}\n"
                f"  сайты: {org.urls}\n"
                f"  свой сайт: {org.own_site}\n"
                f"  соцсеть: {org.social_site}\n"
                f"  карты: {org.yandex_url}"
            )
            if org.own_site and site_checked < 1:
                site_checked += 1
                audit = await auditor.audit(org.own_site)
                print(
                    f"  АУДИТ: bad={audit.is_bad} unknown={audit.unknown} "
                    f"score={audit.score} issues={audit.issues}"
                )
    finally:
        await yandex.close()
        await auditor.close()


if __name__ == "__main__":
    asyncio.run(main())
