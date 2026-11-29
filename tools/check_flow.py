from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.test import BotTestEnvironment

from app import AppContext
from config import load_settings
from handlers import router
from search import SearchManager
from site_audit import SiteAuditor
from yandex_maps import YandexMapsClient


def last_bot(env, user):
    messages = [m for m in user.chat.messages if m.from_user and m.from_user.is_bot]
    return messages[-1] if messages else None


async def main() -> None:
    base = load_settings()
    settings = base.__class__(
        bot_token="42:TEST",
        owner_id=None,
        proxy_url=None,
        batch_size=1,
        message_delay=0.05,
        request_delay=0.1,
        max_pages=2,
        site_timeout=15,
        max_site_bytes=2_500_000,
    )
    yandex = YandexMapsClient()
    auditor = SiteAuditor(timeout=settings.site_timeout, max_bytes=settings.max_site_bytes)
    manager = SearchManager(settings, yandex, auditor)
    app = AppContext(settings=settings, yandex=yandex, auditor=auditor, manager=manager)

    dispatcher = Dispatcher(storage=MemoryStorage(), app=app)
    dispatcher.include_router(router)
    env = BotTestEnvironment(dispatcher=dispatcher, default_wait_timeout=20)
    user = env.user(1000)

    try:
        await user.send("/start")
        print("START:", (last_bot(env, user).text or "").splitlines()[0])

        await user.click("city:4")
        print("CITY:", (last_bot(env, user).text or "").splitlines()[0])

        await user.click("niche:flowers")
        await user.click("niche:done")
        print("MODE:", (last_bot(env, user).text or "").splitlines()[0])

        await user.click("mode:mixed")
        print("SUMMARY:", (last_bot(env, user).text or "").splitlines()[0])

        await user.click("go:start")
        run = app.manager.get(1000)
        if not run:
            print("SEARCH NOT STARTED")
            return

        for _ in range(900):
            if run.paused or not run.running:
                break
            await asyncio.sleep(0.2)

        print(f"SEARCH: sent={run.sent}, paused={run.paused}, running={run.running}, niche_index={run.niche_index}")
        messages = [m for m in user.chat.messages if m.from_user and m.from_user.is_bot]
        print("LAST TEXTS:")
        for m in messages[-5:]:
            print("  -", (m.text or "").splitlines()[0][:100])
        lead_messages = [m for m in messages if m.from_user and m.from_user.is_bot and "🏢" in (m.text or "")]
        if lead_messages:
            print("\nLEAD CARD:\n", lead_messages[-1].text)

        if run.paused:
            await user.click("search:resume", message=messages[-1])
            for _ in range(900):
                if run.paused or not run.running:
                    break
                await asyncio.sleep(0.2)
            print(f"RESUME: sent={run.sent}, paused={run.paused}, running={run.running}")
            messages = [m for m in user.chat.messages if m.from_user and m.from_user.is_bot]
            await user.click("search:stop", message=messages[-1])
        else:
            print("FINISHED WITHOUT PAUSE")

        print("ACTIVE:", len(app.manager.active))
        await user.send("/stop")
        print("STOP:", (last_bot(env, user).text or "").splitlines()[0])

        # Сезонный режим: список ниш не показывается
        await user.send("/start")
        await user.click("city:4")
        await user.click("season:menu")
        await user.click("season:winter")
        await user.click("mode:no_site")
        summary = last_bot(env, user).text or ""
        print("SEASON SUMMARY:", summary.splitlines()[0], "| season:", "Зима" in summary, "| no list:", "Новогодние" not in summary)

        # Свободный город + своя ниша
        await user.send("/start")
        await user.click("city:custom")
        await user.send("Казань")
        await user.click("niche:custom")
        await user.send("автосервис")
        custom_text = last_bot(env, user).text or ""
        print("CUSTOM NICHE:", "автосервис" in custom_text, "|", custom_text.splitlines()[0])
        await user.click("niche:done")
        await user.click("mode:no_site")
        print("CUSTOM SUMMARY:", (last_bot(env, user).text or "").splitlines()[0])
    finally:
        await env.dispose()
        manager.stop_all()
        await yandex.close()
        await auditor.close()


if __name__ == "__main__":
    asyncio.run(main())
