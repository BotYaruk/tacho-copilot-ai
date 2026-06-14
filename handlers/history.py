"""Экран "📊 История смены" Tacho Copilot AI.

Использует:
- core.tacho_core (tacho_snapshot)
- storage.users (load_users, save_users, get_user)
- keyboards.history_kb (history_kb)

Только отображение уже существующих данных из snapshot (Dual Compliance:
EU 561 + ArbZG). Без новых расчётов, без AI/оплаты/подписок/GPS/WebApp.
Новые клавиатуры здесь не создаются (кроме keyboards/history_kb.py).
"""

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message

from core.screen_state import set_current_screen
from core.tacho_core import tacho_snapshot
from keyboards.history_kb import history_kb
from storage.users import get_user, load_users, save_users

router = Router()


def _fmt_duration(seconds: float) -> str:
    """Например: 4500 -> '1ч 15м', 1800 -> '30м'."""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h == 0:
        return f"{m}м"
    return f"{h}ч {m:02d}м"


LEVEL_EMOJI = {"red": "🔴", "yellow": "🟡", "green": "🟢"}


def _level_emoji(violations: list[dict]) -> str:
    """Самый "тяжёлый" уровень из списка нарушений -> 🟢/🟡/🔴."""
    levels = {v.get("level") for v in violations}
    if "red" in levels:
        return LEVEL_EMOJI["red"]
    if "yellow" in levels:
        return LEVEL_EMOJI["yellow"]
    return LEVEL_EMOJI["green"]


def _format_history_text(snapshot: dict) -> str:
    """Текст экрана "📊 История смены" — карточка тахографа за сегодня."""
    today = snapshot["today"]
    eu_violations = snapshot["eu_violations"]
    arbzg_violations = snapshot.get("arbzg_violations", [])

    return "\n".join([
        "📊 История смены",
        "",
        "Сегодня:",
        f"🚛 Вождение: {_fmt_duration(today['driving_seconds'])}",
        f"🔧 Работа: {_fmt_duration(today['other_work_seconds'])}",
        f"⏳ Готовность: {_fmt_duration(today['availability_seconds'])}",
        f"☕ Пауза: {_fmt_duration(today['break_seconds'])}",
        f"🛌 Отдых: {_fmt_duration(today['rest_seconds'])}",
        "",
        f"☀️ День: {_fmt_duration(today['day_seconds'])}",
        f"🌙 Ночь: {_fmt_duration(today['night_seconds'])}",
        "",
        f"⚖️ Рабочее время: {_fmt_duration(today['working_time_seconds'])}",
        "",
        f"🇪🇺 EU 561: {_level_emoji(eu_violations)}",
        f"🇩🇪 ArbZG: {_level_emoji(arbzg_violations)}",
    ])


@router.message(F.text == "📊 История смены")
async def on_history_text(message: Message) -> None:
    """Текстовая кнопка главного меню "📊 История смены"."""
    users = load_users()
    user = get_user(users, message.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    set_current_screen(message.from_user.id, "history")
    await message.answer(
        _format_history_text(snapshot),
        reply_markup=history_kb(),
    )


@router.callback_query(F.data == "history:refresh")
async def on_history_refresh(callback: CallbackQuery) -> None:
    """Кнопка "🔄 Обновить" на экране истории смены."""
    users = load_users()
    user = get_user(users, callback.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    try:
        await callback.message.edit_text(
            _format_history_text(snapshot),
            reply_markup=history_kb(),
        )
    except TelegramBadRequest:
        pass
    await callback.answer("Обновлено")
