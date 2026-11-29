from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import ui
from app import AppContext
from models import Niche, SearchFilters
from niches import NICHE_BY_KEY, SEASON_NICHES

log = logging.getLogger(__name__)
router = Router(name="leadradar")


class Form(StatesGroup):
    city = State()
    city_custom = State()
    niche = State()
    niche_custom = State()
    mode = State()
    confirm = State()
    ready = State()


def _selected_map(data: dict) -> dict:
    selected = data.get("selected_niches")
    return dict(selected) if isinstance(selected, dict) else {}


def _niche_text(selected: dict) -> str:
    if not selected:
        return ui.NICHE_TEXT
    titles = [str(v.get("title") or "") for v in selected.values() if v.get("title")]
    shown = ", ".join(titles[:8])
    if len(titles) > 8:
        shown += f" и ещё {len(titles) - 8}"
    return f"{ui.NICHE_TEXT}\n\n<b>Выбрано:</b> {ui.esc(shown)}"


def _load_filters(data: dict) -> SearchFilters | None:
    payload = data.get("filters")
    if not isinstance(payload, dict):
        return None
    try:
        filters = SearchFilters.from_dict(payload)
    except (TypeError, ValueError):
        return None
    if not filters.city or not filters.niches:
        return None
    return filters


def _build_summary(filters: SearchFilters) -> str:
    return ui.summary_text(filters)


async def _begin_survey(
    message: Message,
    state: FSMContext,
    app: AppContext,
    *,
    edit: bool = False,
) -> None:
    app.manager.stop(message.chat.id)
    await state.clear()
    await state.set_state(Form.city)
    if edit:
        try:
            await message.edit_text(ui.START_TEXT, reply_markup=ui.cities_kb())
            return
        except TelegramBadRequest:
            pass
    await message.answer(ui.START_TEXT, reply_markup=ui.cities_kb())


async def _render_niches(cb: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    selected = _selected_map(data)
    await state.set_state(Form.niche)
    if cb.message:
        try:
            await cb.message.edit_text(
                _niche_text(selected),
                reply_markup=ui.niches_kb(set(selected)),
            )
        except TelegramBadRequest:
            await cb.message.answer(
                _niche_text(selected),
                reply_markup=ui.niches_kb(set(selected)),
            )
    await cb.answer()


async def _start_from_callback(
    cb: CallbackQuery,
    state: FSMContext,
    app: AppContext,
    bot: Bot,
) -> None:
    data = await state.get_data()
    filters = _load_filters(data)
    if not filters:
        await cb.answer("Параметры потерялись, начните заново: /start", show_alert=True)
        return
    chat_id = cb.message.chat.id if cb.message else cb.from_user.id
    existing = app.manager.get(chat_id)
    if existing and existing.running:
        await cb.answer("Поиск уже идёт", show_alert=True)
        return
    await state.set_state(Form.ready)
    if cb.message:
        try:
            await cb.message.edit_text("🚀 <b>Запускаю поиск…</b>", reply_markup=None)
        except TelegramBadRequest:
            pass
    await cb.answer("Запускаю поиск")
    await bot.send_message(
        chat_id,
        "Кнопки меню всегда внизу 👇",
        reply_markup=ui.main_reply_kb(),
    )
    await app.manager.start(
        bot,
        chat_id,
        filters,
    )


# ---------- команды ----------


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, app: AppContext) -> None:
    await _begin_survey(message, state, app)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(ui.HELP_TEXT, reply_markup=ui.main_reply_kb())


@router.message(Command("stop"))
async def cmd_stop(message: Message, app: AppContext) -> None:
    run = app.manager.stop(message.chat.id)
    if run:
        await message.answer("⏹ <b>Поиск остановлен.</b>")
    else:
        await message.answer("Активного поиска нет.")


# ---------- постоянные кнопки ----------


@router.message(F.text == ui.BTN_SEARCH)
async def btn_search(message: Message, state: FSMContext, app: AppContext) -> None:
    await _begin_survey(message, state, app)


@router.message(F.text == ui.BTN_EDIT)
async def btn_edit(message: Message, state: FSMContext, app: AppContext) -> None:
    await _begin_survey(message, state, app)


@router.message(F.text == ui.BTN_STOP)
async def btn_stop(message: Message, app: AppContext) -> None:
    run = app.manager.stop(message.chat.id)
    if run:
        await message.answer("⏹ <b>Поиск остановлен.</b>")
    else:
        await message.answer("Активного поиска нет.")


@router.message(F.text == ui.BTN_HELP)
async def btn_help(message: Message) -> None:
    await message.answer(ui.HELP_TEXT, reply_markup=ui.main_reply_kb())


# ---------- шаг 1: город ----------


@router.callback_query(F.data == "city:custom", StateFilter(Form.city))
async def city_custom(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Form.city_custom)
    if cb.message:
        await cb.message.edit_text(
            "✍️ Напишите название города сообщением — например: <i>Казань</i>.",
            reply_markup=ui.city_custom_kb(),
        )
    await cb.answer()


@router.callback_query(F.data == "city:back", StateFilter(Form.city_custom))
async def city_back(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Form.city)
    if cb.message:
        await cb.message.edit_text(ui.START_TEXT, reply_markup=ui.cities_kb())
    await cb.answer()


@router.callback_query(F.data.startswith("city:"), StateFilter(Form.city))
async def city_choice(cb: CallbackQuery, state: FSMContext) -> None:
    raw = (cb.data or "").split(":", 1)[1]
    try:
        index = int(raw)
    except ValueError:
        await cb.answer("Выберите город из списка", show_alert=True)
        return
    if not 0 <= index < len(ui.CITIES):
        await cb.answer("Город не найден", show_alert=True)
        return
    await state.update_data(city=ui.CITIES[index], selected_niches={})
    await state.set_state(Form.niche)
    if cb.message:
        await cb.message.edit_text(ui.NICHE_TEXT, reply_markup=ui.niches_kb(set()))
    await cb.answer(ui.CITIES[index])


@router.message(StateFilter(Form.city, Form.city_custom), F.text)
async def city_text(message: Message, state: FSMContext) -> None:
    city = " ".join((message.text or "").strip().split())
    if len(city) < 2:
        await message.answer("Напишите название города (минимум 2 буквы).")
        return
    if len(city) > 80:
        await message.answer("Слишком длинное название, попробуйте короче.")
        return
    await state.update_data(city=city, selected_niches={})
    await state.set_state(Form.niche)
    await message.answer(ui.NICHE_TEXT, reply_markup=ui.niches_kb(set()))


# ---------- шаг 2: ниши ----------


@router.callback_query(F.data == "niche:done", StateFilter(Form.niche))
async def niche_done(cb: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    selected = _selected_map(data)
    if not selected:
        await cb.answer("Выберите хотя бы одну нишу", show_alert=True)
        return
    city = str(data.get("city") or "")
    if not city:
        await cb.answer("Город потерялся, начните заново: /start", show_alert=True)
        return
    niches = [Niche.from_dict(v) for v in selected.values() if v.get("query")]
    if not niches:
        await cb.answer("Выберите нишу", show_alert=True)
        return
    filters = SearchFilters(city=city, niches=niches)
    await state.update_data(filters=filters.to_dict())
    await state.set_state(Form.mode)
    if cb.message:
        await cb.message.edit_text(ui.MODE_TEXT, reply_markup=ui.mode_kb())
    await cb.answer()


@router.callback_query(F.data == "niche:custom", StateFilter(Form.niche))
async def niche_custom(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Form.niche_custom)
    if cb.message:
        await cb.message.edit_text(
            "✍️ Напишите свою нишу или ключевые слова — например: "
            "<i>ремонт стиральных машин</i>.",
            reply_markup=ui.niche_custom_kb(),
        )
    await cb.answer()


@router.callback_query(F.data == "niche:back")
async def niche_back(cb: CallbackQuery, state: FSMContext) -> None:
    await _render_niches(cb, state)


@router.callback_query(F.data.startswith("niche:"), StateFilter(Form.niche))
async def niche_toggle(cb: CallbackQuery, state: FSMContext) -> None:
    key = (cb.data or "").split(":", 1)[1]
    niche = NICHE_BY_KEY.get(key)
    if not niche:
        await cb.answer("Ниша не найдена", show_alert=True)
        return
    data = await state.get_data()
    selected = _selected_map(data)
    if key in selected:
        selected.pop(key, None)
    else:
        selected[key] = niche.to_dict()
    await state.update_data(selected_niches=selected)
    if cb.message:
        try:
            await cb.message.edit_text(
                _niche_text(selected),
                reply_markup=ui.niches_kb(set(selected)),
            )
        except TelegramBadRequest:
            pass
    await cb.answer()


@router.message(StateFilter(Form.niche_custom), F.text)
async def niche_custom_text(message: Message, state: FSMContext) -> None:
    text = " ".join((message.text or "").strip().split())
    if len(text) < 2:
        await message.answer("Напишите нишу или ключевые слова (минимум 2 символа).")
        return
    if len(text) > 100:
        await message.answer("Слишком длинно, сократите до 100 символов.")
        return
    data = await state.get_data()
    selected = _selected_map(data)
    key = f"custom_{len(selected) + 1}"
    while key in selected:
        key += "_"
    selected[key] = Niche(key=key, title=text, query=text).to_dict()
    await state.update_data(selected_niches=selected)
    await state.set_state(Form.niche)
    await message.answer(
        _niche_text(selected),
        reply_markup=ui.niches_kb(set(selected)),
    )


@router.callback_query(F.data == "season:menu", StateFilter(Form.niche))
async def season_menu(cb: CallbackQuery) -> None:
    if cb.message:
        await cb.message.edit_text(ui.SEASON_TEXT, reply_markup=ui.season_kb())
    await cb.answer()


@router.callback_query(F.data.startswith("season:"), StateFilter(Form.niche))
async def season_choice(cb: CallbackQuery, state: FSMContext) -> None:
    key = (cb.data or "").split(":", 1)[1]
    niches = SEASON_NICHES.get(key)
    if not niches:
        await cb.answer("Сезон не найден", show_alert=True)
        return
    data = await state.get_data()
    city = str(data.get("city") or "")
    if not city:
        await cb.answer("Город потерялся, начните заново: /start", show_alert=True)
        return
    filters = SearchFilters(city=city, niches=list(niches), mode="no_site", season=key)
    await state.update_data(filters=filters.to_dict(), selected_niches={})
    await state.set_state(Form.mode)
    if cb.message:
        await cb.message.edit_text(ui.MODE_TEXT, reply_markup=ui.mode_kb())
    await cb.answer(f"Сезон: {ui.SEASON_LABELS.get(key, key)}")


# ---------- шаг 3: режим ----------


@router.callback_query(F.data.startswith("mode:"), StateFilter(Form.mode))
async def mode_choice(cb: CallbackQuery, state: FSMContext) -> None:
    mode = (cb.data or "").split(":", 1)[1]
    if mode not in {"no_site", "mixed", "bad_site"}:
        await cb.answer("Неизвестный режим", show_alert=True)
        return
    data = await state.get_data()
    filters = _load_filters(data)
    if not filters:
        await cb.answer("Параметры потерялись, начните заново: /start", show_alert=True)
        return
    filters.mode = mode
    await state.update_data(filters=filters.to_dict())
    await state.set_state(Form.confirm)
    if cb.message:
        await cb.message.edit_text(
            _build_summary(filters),
            reply_markup=ui.summary_kb(),
        )
    await cb.answer()


@router.callback_query(F.data == "go:start", StateFilter(Form.confirm))
async def go_start(cb: CallbackQuery, state: FSMContext, app: AppContext, bot: Bot) -> None:
    await _start_from_callback(cb, state, app, bot)


@router.callback_query(F.data.in_({"go:edit", "go:new"}))
async def go_edit(cb: CallbackQuery, state: FSMContext, app: AppContext) -> None:
    await cb.answer()
    if cb.message:
        await _begin_survey(cb.message, state, app, edit=True)


# ---------- поиск ----------


@router.callback_query(F.data == "search:resume")
async def search_resume(cb: CallbackQuery, app: AppContext) -> None:
    chat_id = cb.message.chat.id if cb.message else cb.from_user.id
    run = app.manager.get(chat_id)
    if not run:
        await cb.answer("Поиск не активен. Начните заново: /start", show_alert=True)
        return
    if run.running:
        await cb.answer("Поиск уже идёт")
        return
    if cb.message:
        try:
            await cb.message.edit_text("▶️ <b>Продолжаю поиск…</b>", reply_markup=None)
        except TelegramBadRequest:
            pass
    await cb.answer("Продолжаю")
    await run.resume()


@router.callback_query(F.data == "search:stop")
async def search_stop(cb: CallbackQuery, app: AppContext) -> None:
    chat_id = cb.message.chat.id if cb.message else cb.from_user.id
    run = app.manager.stop(chat_id)
    if cb.message:
        try:
            await cb.message.edit_text("⏹ <b>Поиск остановлен.</b>", reply_markup=None)
        except TelegramBadRequest:
            pass
    await cb.answer("Поиск остановлен" if run else "Активного поиска нет")


# ---------- устаревшие кнопки и свободный текст ----------


@router.callback_query()
async def stale_callback(cb: CallbackQuery) -> None:
    await cb.answer("Кнопка устарела. Начните заново: /start", show_alert=True)


@router.message()
async def fallback(message: Message) -> None:
    await message.answer(
        "Не понял 🤔 Используйте кнопки меню или команду /help.\n"
        "Чтобы начать заново — /start."
    )
