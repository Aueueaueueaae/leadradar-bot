from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

import ui
from config import Settings
from models import Lead, SearchFilters
from site_audit import SiteAuditor
from yandex_maps import OrgInfo, SearchCard, YandexBlocked, YandexError, YandexMapsClient

log = logging.getLogger(__name__)

BLOCKED_TEXT = (
    "⚠️ <b>Яндекс.Карты временно ограничили доступ</b>\n\n"
    "Похоже на капчу или антибот. Подождите 10–15 минут и попробуйте снова. "
    "Если не помогает — откройте Яндекс.Карты в браузере на этом же устройстве."
)

ERROR_TEXT = (
    "⚠️ <b>Не удалось продолжить поиск</b>\n\n"
    "Произошла ошибка при обращении к Яндекс.Картам или сайту компании. "
    "Попробуйте запустить поиск ещё раз через пару минут."
)


def _site_mode_allows_no_site(mode: str) -> bool:
    return mode in {"no_site", "mixed"}


def _site_mode_allows_bad_site(mode: str) -> bool:
    return mode in {"mixed", "bad_site"}


class LeadSearch:
    def __init__(
        self,
        bot: Bot,
        chat_id: int,
        filters: SearchFilters,
        settings: Settings,
        yandex: YandexMapsClient,
        auditor: SiteAuditor,
    ) -> None:
        self.bot = bot
        self.chat_id = chat_id
        self.filters = filters
        self.settings = settings
        self.yandex = yandex
        self.auditor = auditor

        self.niche_index = 0
        self.page = 0
        self.no_new_pages = 0
        self.seen: set[str] = set()
        self.queue: list[Lead] = []
        self.sent = 0
        self.paused = False
        self.running = False
        self.stopped = False
        self.task: asyncio.Task | None = None
        self._org_cache: dict[str, OrgInfo | None] = {}
        self._status_message_id: int | None = None

    @property
    def exhausted(self) -> bool:
        return self.niche_index >= len(self.filters.niches)

    async def start(self) -> None:
        self.running = True
        self.task = asyncio.create_task(self._run())

    async def resume(self) -> None:
        if self.running:
            return
        self.paused = False
        self.stopped = False
        self.running = True
        self.task = asyncio.create_task(self._run())

    def stop(self) -> None:
        self.stopped = True
        self.running = False
        self.paused = False
        if self.task and not self.task.done():
            self.task.cancel()

    async def _run(self) -> None:
        try:
            while not self.stopped:
                await self._fill_queue()

                if not self.queue:
                    await self._send_finished()
                    return

                while self.queue and not self.stopped:
                    lead = self.queue.pop(0)
                    try:
                        await self.bot.send_message(
                            self.chat_id,
                            ui.format_lead(lead),
                            reply_markup=ui.lead_kb(lead),
                        )
                    except TelegramAPIError:
                        log.exception("Не удалось отправить лид в чат %s", self.chat_id)
                        return

                    self.sent += 1
                    await asyncio.sleep(self.settings.message_delay)

                    if self.sent % self.settings.batch_size == 0:
                        self.paused = True
                        self.running = False
                        await self._send_batch_menu()
                        return

                if self.exhausted:
                    await self._send_finished()
                    return

        except asyncio.CancelledError:
            raise
        except YandexBlocked:
            await self._safe_send(BLOCKED_TEXT)
            self.running = False
        except YandexError as exc:
            log.warning("Yandex error: %s", exc)
            await self._safe_send(ERROR_TEXT)
            self.running = False
        except Exception:
            log.exception("Неожиданная ошибка поиска лидов")
            await self._safe_send(ERROR_TEXT)
            self.running = False
        finally:
            self.running = False

    async def _fill_queue(self) -> None:
        target = self.settings.batch_size
        while len(self.queue) < target and not self.exhausted and not self.stopped:
            niche = self.filters.niches[self.niche_index]
            try:
                cards = await self.yandex.search_page(niche.query, self.filters.city, self.page)
            except (YandexBlocked, YandexError):
                raise

            if not cards:
                self._next_niche()
                continue

            new_on_page = 0
            for card in cards:
                if self.stopped:
                    return
                if card.id in self.seen:
                    continue
                self.seen.add(card.id)

                await asyncio.sleep(self.settings.request_delay)
                org = await self._get_org(card)
                lead = await self._evaluate(card, org, niche.title)
                if lead is None:
                    continue

                self.queue.append(lead)
                new_on_page += 1
                if len(self.queue) >= target:
                    break

            if len(self.queue) >= target:
                break

            self.page += 1
            if new_on_page == 0:
                self.no_new_pages += 1
            else:
                self.no_new_pages = 0

            if self.page >= self.settings.max_pages or self.no_new_pages >= 3:
                self._next_niche()
                continue

            await asyncio.sleep(self.settings.request_delay)

    def _next_niche(self) -> None:
        self.niche_index += 1
        self.page = 0
        self.no_new_pages = 0

    async def _get_org(self, card: SearchCard) -> OrgInfo | None:
        if card.id in self._org_cache:
            return self._org_cache[card.id]
        try:
            org = await self.yandex.fetch_org(card)
        except YandexBlocked:
            raise
        except Exception:
            log.exception("Ошибка загрузки организации %s", card.id)
            org = None
        self._org_cache[card.id] = org
        return org

    async def _evaluate(
        self,
        card: SearchCard,
        org: OrgInfo | None,
        niche_title: str,
    ) -> Lead | None:
        name = org.name if org else card.name
        categories = (org.categories or card.categories) if org else card.categories
        address = (org.address or card.address) if org else card.address
        phones = (org.phones if org else []) or []
        rating = (org.rating or card.rating) if org else card.rating
        reviews = (
            org.reviews if org and org.reviews is not None else card.reviews
        )
        yandex_url = (org.yandex_url if org else card.org_url)
        site_url = None
        status = "unknown"
        issues: list[str] = []

        if org is None:
            if self.filters.mode == "mixed":
                issues = ["не удалось проверить сайт"]
                return Lead(
                    id=card.id,
                    name=name,
                    categories=categories,
                    niche=niche_title,
                    address=address,
                    phones=phones,
                    rating=rating,
                    reviews=reviews,
                    site_url=None,
                    site_status="unknown",
                    site_issues=issues,
                    yandex_url=yandex_url,
                    city=self.filters.city,
                )
            return None

        own_site = org.own_site
        social_site = org.social_site

        if own_site:
            if not _site_mode_allows_bad_site(self.filters.mode):
                return None
            await asyncio.sleep(self.settings.request_delay)
            audit = await self.auditor.audit(own_site)
            if audit.unknown:
                # Сайт закрыт от автоматической проверки — не выдаём как «плохой».
                return None
            if not audit.is_bad:
                return None
            site_url = audit.final_url or own_site
            status = "bad"
            issues = audit.issues
        else:
            if not _site_mode_allows_no_site(self.filters.mode):
                return None
            if social_site:
                site_url = social_site
                status = "social"
                issues = ["только соцсеть, своего сайта нет"]
            else:
                status = "none"
                issues = ["сайта нет"]

        return Lead(
            id=card.id,
            name=name,
            categories=categories,
            niche=niche_title,
            address=address,
            phones=phones,
            rating=rating,
            reviews=reviews,
            site_url=site_url,
            site_status=status,
            site_issues=issues,
            yandex_url=yandex_url,
            city=self.filters.city,
        )

    async def _send_batch_menu(self) -> None:
        text = (
            f"⏸ <b>Нашёл {self.settings.batch_size} компаний</b> "
            f"(всего за поиск: {self.sent}).\n\n"
            "Продолжить поиск или остановиться?"
        )
        if self.exhausted and not self.queue:
            text = (
                f"⏸ <b>Это все найденные компании</b> (всего: {self.sent}).\n\n"
                "Можно остановиться или попробовать другие ниши."
            )
        await self._safe_send(text, reply_markup=ui.batch_kb(self.settings.batch_size))

    async def _send_finished(self) -> None:
        if self.sent == 0:
            text = (
                "🔚 <b>Ничего не нашлось</b>\n\n"
                "Попробуйте другой город, нишу или режим поиска. "
                "Возможно, в этой нише у всех компаний уже есть сайты."
            )
        else:
            text = (
                "🔚 <b>Поиск завершён</b>\n\n"
                f"Всего найдено компаний: <b>{self.sent}</b>."
            )
        await self._safe_send(text, reply_markup=ui.finished_kb())

    async def _safe_send(self, text: str, reply_markup=None) -> None:
        try:
            await self.bot.send_message(self.chat_id, text, reply_markup=reply_markup)
        except TelegramAPIError:
            log.exception("Не удалось отправить сообщение в чат %s", self.chat_id)


class SearchManager:
    def __init__(self, settings: Settings, yandex: YandexMapsClient, auditor: SiteAuditor) -> None:
        self.settings = settings
        self.yandex = yandex
        self.auditor = auditor
        self.active: dict[int, LeadSearch] = {}

    def get(self, chat_id: int) -> LeadSearch | None:
        return self.active.get(chat_id)

    async def start(self, bot: Bot, chat_id: int, filters: SearchFilters) -> LeadSearch:
        self.stop(chat_id)
        run = LeadSearch(bot, chat_id, filters, self.settings, self.yandex, self.auditor)
        self.active[chat_id] = run
        await bot.send_message(
            chat_id,
            "🔎 <b>Ищу компании и проверяю сайты…</b>\n\n"
            "Это может занять от 20 секунд до нескольких минут: Яндекс.Карты отдают "
            "по 5 организаций, каждую карточку я проверяю отдельно. "
            "В сезонном режиме ниши идут подряд.",
            reply_markup=ui.stop_kb(),
        )
        await run.start()
        return run

    def stop(self, chat_id: int) -> LeadSearch | None:
        run = self.active.pop(chat_id, None)
        if run:
            run.stop()
        return run

    def stop_all(self) -> None:
        for chat_id in list(self.active):
            self.stop(chat_id)
