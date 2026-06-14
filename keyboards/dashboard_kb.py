"""Клавиатуры минимального интерфейса Tacho Copilot AI (dashboard).

Только разметка клавиатур (aiogram 3 ReplyKeyboardMarkup / InlineKeyboardMarkup).
Без handlers, без storage, без Telegram Bot instance, без оплаты/AI/подписки/GPS/WebApp.
"""

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from core.tacho_explanations import EXPLANATION_TOPIC_ORDER, EXPLANATION_TOPICS


# Соответствие статуса tacho_state["current_status"] -> callback_data
STATUS_CALLBACKS = {
    "driving": "tacho:driving",
    "work": "tacho:work",
    "availability": "tacho:availability",
    "break": "tacho:break",
    "rest": "tacho:rest",
}

# Заголовки кнопок статусов (для inline-клавиатуры)
STATUS_LABELS = {
    "driving": "🚛 Вождение",
    "work": "🔧 Работа",
    "availability": "⏳ Готовность",
    "break": "☕ Пауза",
    "rest": "🛌 Отдых",
}


def main_dashboard_kb() -> ReplyKeyboardMarkup:
    """Главное меню (reply-клавиатура) Tacho Copilot AI v1.0.

    Минимальное меню: главный экран-вердикт + поддерживающие экраны.
    Переключение статуса — только через inline-кнопки на экране "🚦 Сейчас".
    """
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🚦 Сейчас")],
            [KeyboardButton(text="⚠️ Нарушения"), KeyboardButton(text="❓ Разъяснение")],
            [KeyboardButton(text="📊 История смены"), KeyboardButton(text="🎤 Отзыв")],
        ],
        resize_keyboard=True,
    )


def status_inline_kb(current_status: str | None = None) -> InlineKeyboardMarkup:
    """Inline-клавиатура переключения статуса + кнопка "Подробнее".

    Текущий статус (если есть) помечается значком ✅ перед названием.
    """
    rows = []
    for status, callback_data in STATUS_CALLBACKS.items():
        label = STATUS_LABELS[status]
        if status == current_status:
            label = f"✅ {label}"
        rows.append([InlineKeyboardButton(text=label, callback_data=callback_data)])

    rows.append([InlineKeyboardButton(text="📊 Подробнее", callback_data="tacho:details")])
    rows.append([InlineKeyboardButton(text="🔄 Обновить", callback_data="tacho:refresh")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def worktime_kb(current_status: str | None = None) -> InlineKeyboardMarkup:
    """Inline-клавиатура экрана "🕘 Рабочее время".

    Переключение статуса (2 колонки) + Разъяснение/История + Обновить/Главное меню.
    Текущий статус (если есть) помечается значком ✅ перед названием.
    """
    def _label(status: str) -> str:
        label = STATUS_LABELS[status]
        if status == current_status:
            return f"✅ {label}"
        return label

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=_label("driving"), callback_data="worktime:driving"),
                InlineKeyboardButton(text=_label("work"), callback_data="worktime:work"),
            ],
            [
                InlineKeyboardButton(text=_label("availability"), callback_data="worktime:availability"),
                InlineKeyboardButton(text=_label("break"), callback_data="worktime:break"),
            ],
            [
                InlineKeyboardButton(text="📖 Разъяснение", callback_data="worktime:explain"),
                InlineKeyboardButton(text="📜 История", callback_data="worktime:history"),
            ],
            [
                InlineKeyboardButton(text="🔄 Обновить", callback_data="worktime:refresh"),
                InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav:home"),
            ],
        ]
    )


def main_kb(current_status: str | None = None) -> InlineKeyboardMarkup:
    """Inline-клавиатура главного экрана "🚦 Сейчас" (v1.0).

    Переключение статуса (5 статусов) + Почему так / Детали / Подробнее /
    История / Обновить. Текущий статус помечается значком ✅.
    """
    def _label(status: str) -> str:
        label = STATUS_LABELS[status]
        if status == current_status:
            return f"✅ {label}"
        return label

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=_label("driving"), callback_data="main:driving"),
                InlineKeyboardButton(text=_label("work"), callback_data="main:work"),
            ],
            [
                InlineKeyboardButton(text=_label("availability"), callback_data="main:availability"),
                InlineKeyboardButton(text=_label("break"), callback_data="main:break"),
            ],
            [
                InlineKeyboardButton(text=_label("rest"), callback_data="main:rest"),
            ],
            [
                InlineKeyboardButton(text="📖 Почему так", callback_data="main:why"),
                InlineKeyboardButton(text="⚠️ Детали", callback_data="main:violations"),
            ],
            [
                InlineKeyboardButton(text="📊 Подробнее", callback_data="main:details"),
                InlineKeyboardButton(text="📜 История", callback_data="main:history"),
            ],
            [
                InlineKeyboardButton(text="🔄 Обновить", callback_data="main:refresh"),
            ],
        ]
    )


def explanation_topics_kb() -> InlineKeyboardMarkup:
    """Inline-клавиатура списка тем "❓ Разъяснение".

    Темы и порядок берутся из core.tacho_explanations.EXPLANATION_TOPIC_ORDER.
    """
    rows = []
    for topic_id in EXPLANATION_TOPIC_ORDER:
        title = EXPLANATION_TOPICS[topic_id]["title"]
        rows.append([InlineKeyboardButton(text=title, callback_data=f"explain:{topic_id}")])

    rows.append([InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav:home")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def home_only_kb() -> InlineKeyboardMarkup:
    """Навигационная inline-клавиатура: только "Главное меню" (на "🚦 Сейчас").

    Используется для экранов, открытых с главного экрана ("Почему так",
    "Детали", "Подробнее"), где "Назад" к списку тем разъяснений был бы
    нелогичным — единственный осмысленный возврат здесь — на "🚦 Сейчас".
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🏠 На главный экран", callback_data="nav:home")]
        ]
    )


def back_home_kb() -> InlineKeyboardMarkup:
    """Навигационная inline-клавиатура: "Назад" и "Главное меню"."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ Назад", callback_data="nav:back"),
                InlineKeyboardButton(text="🏠 Главное меню", callback_data="nav:home"),
            ]
        ]
    )
