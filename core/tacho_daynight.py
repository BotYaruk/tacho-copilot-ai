"""Разбиение временных интервалов на дневное и ночное время (MVP).

ВАЖНО: это НЕ официальный тахограф и НЕ замена юридическому учёту времени.
Это упрощённый информационный помощник по простому правилу локального времени:

🌞 День:  06:00 -> 22:00
🌙 Ночь: 22:00 -> 06:00

Зарплатные надбавки (Zuschläge), правила "ночной работы" по ArbZG и
предупреждения здесь НЕ реализуются — только разбиение интервала на секунды
дня/ночи.

Источник: D:\\ADR\\PROMT\\adr-copilot\\runtime\\data_adr.py
(_next_day_night_boundary_ts, _split_day_night_seconds), перенесено и
адаптировано (возврат dict вместо tuple, добавлена is_night_time).
"""

from datetime import datetime, timedelta

from core.tacho_rules import DAY_START_HOUR, NIGHT_START_HOUR


def is_night_time(ts: float) -> bool:
    """True, если момент ts (unix timestamp) попадает в ночной интервал
    [NIGHT_START_HOUR, DAY_START_HOUR) по локальному времени."""
    hour = datetime.fromtimestamp(ts).hour
    return hour >= NIGHT_START_HOUR or hour < DAY_START_HOUR


def _next_day_night_boundary_ts(ts: float) -> float:
    """Следующая граница день/ночь (06:00 или 22:00 по локальному времени) после ts."""
    dt = datetime.fromtimestamp(ts)
    candidates = []
    for hour in (DAY_START_HOUR, NIGHT_START_HOUR):
        cand = dt.replace(hour=hour, minute=0, second=0, microsecond=0)
        if cand <= dt:
            cand += timedelta(days=1)
        candidates.append(cand)
    return min(c.timestamp() for c in candidates)


def split_day_night_seconds(start_ts: float, end_ts: float) -> dict:
    """Разделить интервал [start_ts, end_ts) на дневное (🌞) и ночное (🌙) время.

    🌙 Ночь: с NIGHT_START_HOUR (22:00) до DAY_START_HOUR (06:00).
    🌞 День: с DAY_START_HOUR (06:00) до NIGHT_START_HOUR (22:00).
    Интервалы, пересекающие границу, корректно делятся на части.

    Возвращает {"day_seconds": ..., "night_seconds": ...}.
    """
    if end_ts <= start_ts:
        return {"day_seconds": 0.0, "night_seconds": 0.0}

    day_seconds = 0.0
    night_seconds = 0.0
    cur = start_ts
    while cur < end_ts:
        is_night = is_night_time(cur)
        boundary = _next_day_night_boundary_ts(cur)
        chunk_end = min(end_ts, boundary)
        duration = chunk_end - cur
        if is_night:
            night_seconds += duration
        else:
            day_seconds += duration
        cur = chunk_end

    return {"day_seconds": day_seconds, "night_seconds": night_seconds}
