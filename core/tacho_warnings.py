"""Warning Engine — предупреждения о приближении лимита непрерывного
вождения (4ч30м) до обязательной паузы.

ВАЖНО: это НЕ официальный тахограф и НЕ замена юридическому учёту времени.
Это упрощённый информационный помощник. Пороги — ориентировочные, не являются
юридической консультацией. Сверяйся с тахографом и официальными правилами.

Пока единственный лимит — непрерывное вождение (CONTINUOUS_DRIVE_LIMIT_SEC);
9ч/10ч/56ч/90ч/отдых здесь не рассматриваются.

Источник: D:\\ADR\\PROMT\\adr-copilot\\runtime\\data_adr.py (get_warning_status),
логика порогов перенесена, сигнатура и форма возврата адаптированы под
работу с "сырым" значением continuous_driving_seconds вместо snapshot.
"""

from core.tacho_rules import (
    CONTINUOUS_DRIVE_LIMIT_SEC,
    CONTINUOUS_DRIVE_WARN_30MIN_SEC,
    CONTINUOUS_DRIVE_WARN_20MIN_SEC,
    CONTINUOUS_DRIVE_WARN_10MIN_SEC,
    CONTINUOUS_DRIVE_WARN_5MIN_SEC,
    CONTINUOUS_DRIVE_WARN_3MIN_SEC,
    CONTINUOUS_DRIVE_WARN_1MIN_SEC,
)


def get_warning_status(continuous_driving_seconds: float) -> dict:
    """Статус предупреждения по непрерывному вождению (лимит 4ч30м).

    Возвращает dict:
    {
        "level": "ok" | "info" | "warning" | "danger" | "limit",
        "label": "...",
        "remaining_seconds": ...,  # сколько секунд осталось до лимита (>= 0)
        "limit_seconds": ...,      # сам лимит (CONTINUOUS_DRIVE_LIMIT_SEC)
        "used_seconds": ...,       # сколько уже отработано непрерывно
    }
    """
    used = continuous_driving_seconds
    limit = CONTINUOUS_DRIVE_LIMIT_SEC
    left = limit - used
    remaining = max(0.0, left)

    if left <= 0:
        level, label = "limit", "🚨 Требуется обязательная пауза"
    elif left <= CONTINUOUS_DRIVE_WARN_1MIN_SEC:
        level, label = "danger", "🔴 До паузы осталась 1 минута"
    elif left <= CONTINUOUS_DRIVE_WARN_3MIN_SEC:
        level, label = "danger", "🔴 До паузы осталось менее 3 минут"
    elif left <= CONTINUOUS_DRIVE_WARN_5MIN_SEC:
        level, label = "warning", "🟠 До паузы осталось менее 5 минут"
    elif left <= CONTINUOUS_DRIVE_WARN_10MIN_SEC:
        level, label = "warning", "🟠 До паузы осталось менее 10 минут"
    elif left <= CONTINUOUS_DRIVE_WARN_20MIN_SEC:
        level, label = "info", "🟡 До паузы осталось менее 20 минут"
    elif left <= CONTINUOUS_DRIVE_WARN_30MIN_SEC:
        level, label = "info", "🟡 До паузы осталось менее 30 минут"
    else:
        level, label = "ok", "✅ В пределах нормы"

    return {
        "level": level,
        "label": label,
        "remaining_seconds": remaining,
        "limit_seconds": limit,
        "used_seconds": used,
    }
