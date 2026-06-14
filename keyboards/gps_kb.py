"""Клавиатура экрана "📍 GPS" Tacho Copilot AI.

Только разметка клавиатуры (aiogram 3 InlineKeyboardMarkup).
Без handlers, без storage, без Telegram Bot instance.
"""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def gps_kb() -> InlineKeyboardMarkup:
    """Inline-клавиатура экрана "📍 GPS": обновить / главное меню."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Обновить", callback_data="gps:refresh")],
            [InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav:home")],
        ]
    )


def movement_confirm_kb() -> InlineKeyboardMarkup:
    """Inline-клавиатура подтверждения "Похоже, вы начали движение": Да / Нет."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Да", callback_data="gps:confirm_driving"),
                InlineKeyboardButton(text="❌ Нет", callback_data="gps:decline_movement"),
            ]
        ]
    )


def stop_confirm_kb() -> InlineKeyboardMarkup:
    """Inline-клавиатура вопроса "Вы остановились. Что сейчас?"."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔧 Работа", callback_data="gps:stop_work")],
            [InlineKeyboardButton(text="⏳ Готовность", callback_data="gps:stop_availability")],
            [InlineKeyboardButton(text="☕ Пауза", callback_data="gps:stop_break")],
            [InlineKeyboardButton(text="🛌 Отдых", callback_data="gps:stop_rest")],
            [InlineKeyboardButton(text="🚛 Продолжаю движение", callback_data="gps:stop_continue_driving")],
        ]
    )
