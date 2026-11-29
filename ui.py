from __future__ import annotations

import html
from urllib.parse import urlsplit

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from models import Lead, SearchFilters
from niches import NICHES, SEASON_LABELS

BTN_SEARCH = "🔍 Новый поиск"
BTN_EDIT = "⚙️ Параметры"
BTN_STOP = "⏹ Остановить"
BTN_HELP = "❓ Помощь"

CITIES = [
    "Москва",
    "Санкт-Петербург",
    "Новосибирск",
    "Екатеринбург",
    "Казань",
    "Нижний Новгород",
    "Челябинск",
    "Самара",
    "Омск",
    "Ростов-на-Дону",
    "Уфа",
    "Красноярск",
    "Воронеж",
    "Пермь",
    "Волгоград",
    "Краснодар",
    "Саратов",
    "Тюмень",
    "Владивосток",
    "Сочи",
]

MODE_LABELS = {
    "no_site": "только без сайта",
    "mixed": "без сайта + проблемные сайты",
    "bad_site": "только проблемные сайты",
}

START_TEXT = (
    "👋 <b>Привет!</b> Я ищу компании, которым можно продать сайт или лендинг.\n\n"
    "Сначала выберите город, затем ниши. Я пройду по Яндекс.Картам, проверю сайты "
    "и покажу компании без сайта или с проблемным сайтом.\n\n"
    "🏙 <b>Шаг 1 из 3.</b> В каком городе ищем?"
)

NICHE_TEXT = (
    "🔎 <b>Шаг 2 из 3.</b> Выберите ниши (можно несколько) "
    "или сезонный набор.\n\n"
    "Карточки можно отмечать по одной, затем нажмите «Готово»."
)

SEASON_TEXT = (
    "🌦 <b>Сезонные ниши</b>\n\n"
    "Выберите сезон — я сам возьму приоритетные для него ниши и пройду их подряд. "
    "Список ниш показывать не буду."
)

MODE_TEXT = (
    "🧭 <b>Шаг 3 из 3.</b> Кого показывать?\n\n"
    "• <b>Только без сайта</b> — самый горячий вариант для продажи лендинга.\n"
    "• <b>Без сайта + проблемные</b> — добавлю компании с плохими сайтами.\n"
    "• <b>Только проблемные</b> — компании с сайтом, который стоит переделать."
)

HELP_TEXT = (
    "❓ <b>Как это работает</b>\n\n"
    "1. Выбираете город.\n"
    "2. Отмечаете одну или несколько ниш либо выбираете сезонный набор.\n"
    "3. Выбираете режим: только без сайта, без сайта + проблемные сайты, "
    "только проблемные сайты.\n"
    "4. Бот ищет компании в Яндекс.Картах, проверяет наличие сайта и "
    "прогоняет сайт по эвристикам: мобильная адаптация, HTTPS, формы, "
    "устаревшая вёрстка, скорость, навигация и т.п.\n"
    "5. Выдаёт по 10 компаний, затем спрашивает: продолжить или остановить.\n\n"
    "⚠️ Проверка сайта — автоматическая, по косвенным признакам. "
    "«Плохой сайт» — это повод присмотреться, а не окончательный вердикт.\n\n"
    "Команды:\n"
    "/start — новый поиск\n"
    "/stop — остановить текущий поиск\n"
    "/help — эта справка"
)


def esc(value: str) -> str:
    return html.escape(str(value or ""), quote=True)


def _site_host(url: str | None) -> str:
    if not url:
        return ""
    host = urlsplit(url).hostname or url
    return host.removeprefix("www.")


def main_reply_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_SEARCH), KeyboardButton(text=BTN_EDIT)],
            [KeyboardButton(text=BTN_STOP), KeyboardButton(text=BTN_HELP)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Выберите город или напишите его…",
    )


def cities_kb() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(CITIES), 2):
        rows.append(
            [
                InlineKeyboardButton(text=city, callback_data=f"city:{i + j}")
                for j, city in enumerate(CITIES[i : i + 2])
            ]
        )
    rows.append([InlineKeyboardButton(text="✍️ Другой город", callback_data="city:custom")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def city_custom_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Назад к списку", callback_data="city:back")],
        ]
    )


def niche_custom_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Назад к нишам", callback_data="niche:back")],
        ]
    )


def niches_kb(selected: set[str]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(NICHES), 2):
        row = []
        for niche in NICHES[i : i + 2]:
            mark = "✅" if niche.key in selected else "⬜"
            row.append(
                InlineKeyboardButton(
                    text=f"{mark} {niche.title}",
                    callback_data=f"niche:{niche.key}",
                )
            )
        rows.append(row)
    rows.append(
        [
            InlineKeyboardButton(text="🌦 Сезонные ниши", callback_data="season:menu"),
            InlineKeyboardButton(
                text=f"✅ Готово ({len(selected)})",
                callback_data="niche:done",
            ),
        ]
    )
    rows.append([InlineKeyboardButton(text="✍️ Своя ниша", callback_data="niche:custom")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def season_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="❄️ Зима", callback_data="season:winter"),
                InlineKeyboardButton(text="🌱 Весна", callback_data="season:spring"),
            ],
            [
                InlineKeyboardButton(text="☀️ Лето", callback_data="season:summer"),
                InlineKeyboardButton(text="🍂 Осень", callback_data="season:autumn"),
            ],
            [InlineKeyboardButton(text="⬅️ Назад к нишам", callback_data="niche:back")],
        ]
    )


def mode_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚫 Только без сайта",
                    callback_data="mode:no_site",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🧩 Без сайта + проблемные сайты",
                    callback_data="mode:mixed",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⚠️ Только проблемные сайты",
                    callback_data="mode:bad_site",
                )
            ],
            [InlineKeyboardButton(text="⬅️ Назад к нишам", callback_data="niche:back")],
        ]
    )


def summary_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Начать поиск", callback_data="go:start")],
            [InlineKeyboardButton(text="✏️ Изменить параметры", callback_data="go:edit")],
        ]
    )


def stop_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⏹ Остановить поиск", callback_data="search:stop")],
        ]
    )


def batch_kb(batch_size: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"▶️ Продолжить (ещё {batch_size})",
                    callback_data="search:resume",
                ),
                InlineKeyboardButton(text="⏹ Остановить", callback_data="search:stop"),
            ],
            [InlineKeyboardButton(text="⚙️ Изменить параметры", callback_data="go:edit")],
        ]
    )


def finished_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔍 Новый поиск", callback_data="go:new")],
        ]
    )


def lead_kb(lead: Lead) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="🗺 Открыть в Яндекс.Картах", url=lead.yandex_url)],
    ]
    if lead.site_url:
        rows.append([InlineKeyboardButton(text="🌐 Открыть сайт", url=lead.site_url)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _plural_reviews(value: int) -> str:
    last = value % 10
    last_two = value % 100
    if 11 <= last_two <= 14:
        return "оценок"
    if last == 1:
        return "оценка"
    if 2 <= last <= 4:
        return "оценки"
    return "оценок"


def format_lead(lead: Lead) -> str:
    lines = [f"🏢 <b>{esc(lead.name)}</b>"]
    tags = list(dict.fromkeys([lead.niche, *lead.categories[:3]]))
    lines.append(f"🏷 <b>Ниша:</b> {esc(' · '.join(tags))}")
    lines.append(f"📍 <b>Адрес:</b> {esc(lead.address or 'не указан')}")
    if lead.phones:
        phones = list(dict.fromkeys(lead.phones))
        lines.append(f"📞 <b>Телефон:</b> {esc(', '.join(phones[:2]))}")
    if lead.rating:
        reviews = f" ({lead.reviews} {_plural_reviews(lead.reviews)})" if lead.reviews else ""
        lines.append(f"⭐ <b>Рейтинг:</b> {esc(lead.rating)}{reviews}")

    if lead.site_status == "none":
        lines.append("🌐 <b>Сайт:</b> нет — потенциальный клиент на лендинг")
    elif lead.site_status == "social":
        lines.append(
            f'🌐 <b>Сайт:</b> только соцсеть — <a href="{esc(lead.site_url)}">{esc(_site_host(lead.site_url))}</a>'
        )
    elif lead.site_status == "bad":
        lines.append(
            f'🌐 <b>Сайт:</b> <a href="{esc(lead.site_url)}">{esc(_site_host(lead.site_url))}</a>'
        )
        if lead.site_issues:
            issues = "; ".join(lead.site_issues[:6])
            lines.append(f"⚠️ <b>Проблемы:</b> {esc(issues)}")
    elif lead.site_status == "unknown":
        lines.append("🌐 <b>Сайт:</b> не удалось проверить автоматически")

    lines.append(f'🗺 <a href="{esc(lead.yandex_url)}">Открыть в Яндекс.Картах</a>')
    return "\n".join(lines)


def summary_text(filters: SearchFilters) -> str:
    if filters.season:
        niche_text = f"{SEASON_LABELS.get(filters.season, filters.season)} · приоритетные сезонные ниши ({len(filters.niches)})"
    else:
        titles = [n.title for n in filters.niches]
        if len(titles) > 5:
            niche_text = ", ".join(titles[:5]) + f" и ещё {len(titles) - 5}"
        else:
            niche_text = ", ".join(titles)
    mode = MODE_LABELS.get(filters.mode, filters.mode)
    return (
        "✅ <b>Параметры поиска</b>\n\n"
        f"🏙 <b>Город:</b> {esc(filters.city)}\n"
        f"🔎 <b>Ниши:</b> {esc(niche_text)}\n"
        f"🧭 <b>Режим:</b> {esc(mode)}\n\n"
        "Нажмите «Начать поиск» — я пройду по Яндекс.Картам и проверю сайты."
    )
