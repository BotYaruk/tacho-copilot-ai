"""ArbZG-слой (рабочее время в Германии) — независимый от EU 561/2006.

ВАЖНО: это НЕ официальный тахограф и НЕ замена юридическому учёту времени.
Это упрощённый информационный помощник. Пороговые значения — ориентировочные,
не являются юридической консультацией. Точные нормы и исключения для водителей
уточняй в трудовом договоре/коллективном соглашении и у работодателя.

EU 561/2006 регулирует вождение и отдых. ArbZG регулирует общее рабочее время
(вождение + работа + частично готовность) и не должен смешиваться с EU-слоем
(см. core/tacho_warnings.py — это другой, EU-слой).

Используются уже существующие пороги рабочего времени из core/tacho_rules.py:
DAILY_WORK_WARNING_SEC (8ч) и DAILY_WORK_LIMIT_SEC (10ч).

Только чистая Python-логика, без aiogram/Telegram/handlers/keyboards/storage.
"""

from core.tacho_rules import DAILY_WORK_LIMIT_SEC, DAILY_WORK_WARNING_SEC

# Информационные пороги ночной работы (без штрафов, только классификация)
NIGHT_WORK_NOTICE_SEC = 2 * 3600  # 2ч — "существенная" ночная работа


def _format_duration(seconds: float) -> str:
    """Например: 4500 -> '1ч 15м', 1800 -> '30м'."""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h == 0:
        return f"{m}м"
    return f"{h}ч {m:02d}м"


def classify_daily_working_time(working_time_seconds: float) -> dict:
    """Классификация рабочего времени за день по ArbZG (ориентировочно).

    Пороги:
    - до 8ч -> "ok"
    - от 8ч до 10ч -> "warning"
    - свыше 10ч -> "limit"

    Возвращает {"level", "label", "used_seconds"}.
    """
    used = working_time_seconds

    if used > DAILY_WORK_LIMIT_SEC:
        level, label = "limit", "🔴 Рабочее время превышает дневной лимит (10ч)"
    elif used > DAILY_WORK_WARNING_SEC:
        level, label = "warning", "🟠 Рабочее время приближается к лимиту (>8ч)"
    else:
        level, label = "ok", "🟢 Рабочее время в пределах нормы"

    return {
        "level": level,
        "label": label,
        "used_seconds": used,
    }


def classify_night_work(night_seconds: float) -> dict:
    """Информационная классификация ночной работы (без штрафов).

    Пороги:
    - 0 -> "none"
    - >0 и < NIGHT_WORK_NOTICE_SEC (2ч) -> "info"
    - >= NIGHT_WORK_NOTICE_SEC -> "notice"

    Возвращает {"level", "label", "night_seconds"}.
    """
    night = night_seconds

    if night <= 0:
        level, label = "none", "🌞 Ночной работы не было"
    elif night < NIGHT_WORK_NOTICE_SEC:
        level, label = "info", "🌗 Небольшая ночная работа"
    else:
        level, label = "notice", "🌙 Существенная ночная работа"

    return {
        "level": level,
        "label": label,
        "night_seconds": night,
    }


def detect_arbzg_violations(working_time_seconds: float, night_seconds: float = 0.0) -> list[dict]:
    """Список предупреждений ArbZG: [{level, title, reason, action}, ...].

    Формулировки намеренно осторожные (Safety Rule): "Возможное нарушение",
    "Предупреждение", "Сверьтесь с трудовым договором" — никогда "вы нарушили
    закон" / "это незаконно" / "вы в безопасности по закону".

    Полностью независим от EU 561 (core.tacho_warnings / detect_tacho_violations).
    """
    items: list[dict] = []

    work_status = classify_daily_working_time(working_time_seconds)

    if work_status["level"] == "limit":
        items.append({
            "level": "red",
            "title": "Рабочее время превышает дневной лимит",
            "reason": f"Рабочее время сегодня {_format_duration(working_time_seconds)} "
                      f"превышает 10ч.",
            "action": "Завершить смену как можно скорее. Сверьтесь с трудовым "
                      "договором/коллективным соглашением.",
        })
    elif work_status["level"] == "warning":
        items.append({
            "level": "yellow",
            "title": "Рабочее время приближается к лимиту",
            "reason": f"Рабочее время сегодня {_format_duration(working_time_seconds)} "
                      f"превышает 8ч.",
            "action": "Контролировать окончание смены.",
        })

    night_status = classify_night_work(night_seconds)
    if night_status["level"] == "notice":
        items.append({
            "level": "yellow",
            "title": "Существенная ночная работа",
            "reason": f"Ночная работа сегодня: {_format_duration(night_seconds)}.",
            "action": "Учитывай при планировании следующего отдыха. "
                      "Сверьтесь с трудовым договором — для ночной работы "
                      "могут действовать дополнительные правила.",
        })

    if not items:
        items.append({
            "level": "green",
            "title": "Нарушений ArbZG не обнаружено",
            "reason": "По отслеживаемым данным рабочее время в пределах нормы.",
            "action": "Продолжай в том же режиме.",
        })

    return items
