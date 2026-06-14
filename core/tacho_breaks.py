"""Классификация последовательности блоков "Перерыв" по правилам EU 561/2006.

ВАЖНО: это НЕ официальный тахограф и НЕ замена юридическому учёту времени.
Это упрощённый информационный помощник. Классификация — ориентировочная,
не является юридической консультацией. Сверяйся с тахографом и
официальными правилами.

Источник: D:\\ADR\\PROMT\\adr-copilot\\runtime\\data_adr.py
(classify_break_sequence), перенесено без изменения логики.
"""

from core.tacho_rules import (
    FULL_BREAK_SEC,
    SPLIT_BREAK_FIRST_MIN_SEC,
    SPLIT_BREAK_SECOND_MIN_SEC,
)


def classify_break_sequence(durations: list[float]) -> dict | None:
    """Классификация последовательности завершённых блоков "Перерыв" по правилам
    split break EU 561/2006.

    - Любой блок >=45 мин -> "45 минут подряд" (требование выполнено).
    - Блок >=15 мин, после которого (в этом порядке) идёт блок >=30 мин ->
      "Split Break 15+30" (требование выполнено). Порядок 30->15 не считается.
    - Иначе (если были перерывы, но условия не выполнены) -> "Недостаточная".
    - Если перерывов не было -> None.

    Только распознавание и отображение — без предупреждений/перерасчётов.
    """
    if not durations:
        return None

    first_seconds = None
    for d in durations:
        if d >= FULL_BREAK_SEC:
            return {"level": "full45", "label": "✅ 45 минут", "duration_seconds": d}
        if first_seconds is None and d >= SPLIT_BREAK_FIRST_MIN_SEC:
            first_seconds = d
        elif first_seconds is not None and d >= SPLIT_BREAK_SECOND_MIN_SEC:
            return {
                "level": "split_15_30",
                "label": "✅ Split Break 15+30",
                "first_seconds": first_seconds,
                "second_seconds": d,
            }

    return {"level": "insufficient", "label": "⚠ Недостаточная", "duration_seconds": durations[-1]}
