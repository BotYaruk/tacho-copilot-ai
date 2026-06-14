"""Классификация блоков "Отдых" по правилам EU 561/2006.

ВАЖНО: это НЕ официальный тахограф и НЕ замена юридическому учёту времени.
Это упрощённый информационный помощник. Классификация — ориентировочная,
не является юридической консультацией. Сверяйся с тахографом и
официальными правилами.

Источник: D:\\ADR\\PROMT\\adr-copilot\\runtime\\data_adr.py
(classify_daily_rest, classify_weekly_rest), перенесено без изменения логики.
"""

from core.tacho_rules import (
    DAILY_REST_NORMAL_SEC,
    DAILY_REST_REDUCED_SEC,
    WEEKLY_REST_NORMAL_SEC,
    WEEKLY_REST_REDUCED_SEC,
)


def classify_daily_rest(duration_seconds: float) -> dict:
    """Классификация блока "Отдых" по правилам ежедневного отдыха EU 561/2006.

    Только ежедневный отдых (11ч / 9ч) — недельный отдых, сокращённые недельные
    отдыхи, компенсации и циклы здесь не рассматриваются.
    """
    if duration_seconds >= DAILY_REST_NORMAL_SEC:
        level, label = "full", "✅ Полноценный ежедневный отдых"
    elif duration_seconds >= DAILY_REST_REDUCED_SEC:
        level, label = "reduced", "⚠ Сокращённый ежедневный отдых"
    else:
        level, label = "insufficient", "❌ Недостаточный отдых"
    return {"level": level, "label": label, "duration_seconds": duration_seconds}


def classify_weekly_rest(duration_seconds: float) -> dict | None:
    """Классификация блока "Отдых" по правилам недельного отдыха EU 561/2006.

    Только классификация (45ч / 24ч) — компенсация сокращённого недельного
    отдыха, правило 3 недель и недельные циклы здесь не рассматриваются.
    Блоки короче 24ч недельным отдыхом не считаются.
    """
    if duration_seconds >= WEEKLY_REST_NORMAL_SEC:
        level, label = "full", "✅ Полноценный недельный отдых"
    elif duration_seconds >= WEEKLY_REST_REDUCED_SEC:
        level, label = "reduced", "⚠ Сокращённый недельный отдых"
    else:
        return None
    return {"level": level, "label": label, "duration_seconds": duration_seconds}
