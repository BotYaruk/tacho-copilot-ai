"""Последний известный экран пользователя Tacho Copilot AI (v1.0.1).

Лёгкое in-memory хранилище "на каком экране сейчас водитель" — используется
только для контекста в отзывах (core/feedback_storage.py: поле "screen").
Не персистентное (сбрасывается при перезапуске бота), не связано с
users.json/tacho_state и не участвует в логике тахографа/EU561/ArbZG.

Известные значения screen: "main", "worktime", "details", "violations",
"history", "explain". Если экран неизвестен — "unknown".
"""

_current_screen: dict[str, str] = {}


def set_current_screen(user_id: int | str, screen: str) -> None:
    """Запомнить текущий экран пользователя."""
    _current_screen[str(user_id)] = screen


def get_current_screen(user_id: int | str) -> str:
    """Вернуть последний известный экран пользователя ("unknown", если нет)."""
    return _current_screen.get(str(user_id), "unknown")
