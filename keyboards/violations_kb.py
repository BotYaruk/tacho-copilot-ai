"""Клавиатура экрана "⚠️ Нарушения" Tacho Copilot AI.

Только разметка клавиатуры (aiogram 3 InlineKeyboardMarkup).
Без handlers, без storage, без Telegram Bot instance.
"""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def violations_kb(show_actions: bool = False) -> InlineKeyboardMarkup:
    """Inline-клавиатура экрана "⚠️ Нарушения": быстрые действия / обновить / главное меню.

    show_actions=True добавляет кнопки "☕ Начать паузу" и "🛌 Начать отдых"
    (показываются только при нарушении уровня yellow/orange/red/critical).
    """
    rows = []
    if show_actions:
        rows.append([InlineKeyboardButton(text="☕ Начать паузу", callback_data="violations:start_break")])
        rows.append([InlineKeyboardButton(text="🛌 Начать отдых", callback_data="violations:start_rest")])

    rows.append([InlineKeyboardButton(text="🔄 Обновить", callback_data="violations:refresh")])
    rows.append([InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav:home")])

    return InlineKeyboardMarkup(inline_keyboard=rows)
