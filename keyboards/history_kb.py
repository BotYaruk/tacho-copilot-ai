"""Клавиатура экрана "📊 История смены" Tacho Copilot AI.

Только разметка клавиатуры (aiogram 3 InlineKeyboardMarkup).
Без handlers, без storage, без Telegram Bot instance.
"""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def history_kb() -> InlineKeyboardMarkup:
    """Inline-клавиатура экрана "📊 История смены": обновить / главное меню."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Обновить", callback_data="history:refresh")],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav:home")],
        ]
    )
