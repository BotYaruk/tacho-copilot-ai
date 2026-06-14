"""Recommendations / Violations formatter — "⚠️ Нарушения и рекомендации".

ВАЖНО: это НЕ официальный тахограф и НЕ замена юридическому учёту времени.
Это упрощённый информационный помощник. Формулировки намеренно осторожные
(Safety Rule): "Возможное нарушение", "Предупреждение", "По отслеживаемым
данным" — никогда "вы нарушили закон" / "это незаконно".

Только чистая Python-логика, без aiogram/Telegram/handlers/keyboards/storage.

Берёт уже посчитанные данные из snapshot (warning["remaining_seconds"],
today["continuous_driving_seconds"], arbzg_violations) и не меняет
core/tacho_rules.py, core/tacho_warnings.py, core/tacho_arbzg.py.
"""

# Сколько секунд "запаса" оставлять при рекомендации времени следующей паузы.
RECOMMENDED_BREAK_BUFFER_SEC = 5 * 60  # 5 минут


def _format_duration(seconds: float) -> str:
    """Например: 4500 -> '1ч 15м', 1800 -> '30м'."""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h == 0:
        return f"{m}м"
    return f"{h}ч {m:02d}м"


def classify_break_violation(remaining_seconds: float, continuous_driving_seconds: float) -> dict:
    """EU 561 — статус обязательной паузы как {level, title, reason, action}.

    Уровни: green / yellow / orange / red / critical.
    - > 60 мин до паузы   -> green
    - <= 60 мин          -> yellow
    - <= 30 мин          -> orange
    - <= 5 мин           -> red
    - лимит достигнут    -> critical
    """
    remaining = max(0.0, remaining_seconds)
    reason = f"непрерывное вождение {_format_duration(continuous_driving_seconds)}"

    if remaining <= 0:
        return {
            "level": "critical",
            "title": "🚨 Требуется обязательная пауза",
            "reason": reason,
            "action": "Сделай паузу не менее 45 минут как можно скорее. Сверься с тахографом.",
        }

    if remaining <= 5 * 60:
        return {
            "level": "red",
            "title": f"🔴 До обязательной паузы осталось {_format_duration(remaining)}",
            "reason": reason,
            "action": f"Найди место для остановки. Сделай паузу 45 минут в течение "
                      f"ближайших {_format_duration(remaining)}.",
        }

    if remaining <= 30 * 60:
        return {
            "level": "orange",
            "title": f"🟠 До обязательной паузы осталось {_format_duration(remaining)}",
            "reason": reason,
            "action": f"Найди место для остановки. Сделай паузу 45 минут в течение "
                      f"ближайших {_format_duration(remaining)}.",
        }

    if remaining <= 60 * 60:
        return {
            "level": "yellow",
            "title": f"🟡 До обязательной паузы осталось {_format_duration(remaining)}",
            "reason": reason,
            "action": "Запланируй место для паузы.",
        }

    return {
        "level": "green",
        "title": "🟢 Нарушений не обнаружено",
        "reason": reason,
        "action": "Продолжай в том же режиме.",
    }


def classify_drive_recommendation(remaining_seconds: float) -> dict:
    """Краткая рекомендация по продолжению движения как {level, title}.

    Уровни:
    - > 60 мин  -> green  "🟢 Можно продолжать движение"
    - <= 60 мин -> yellow "🟡 Запланируйте место для паузы"
    - <= 30 мин -> orange "🟠 Найдите место для остановки"
    - лимит достигнут -> critical "🚨 Требуется обязательная пауза"
    """
    remaining = max(0.0, remaining_seconds)

    if remaining <= 0:
        return {"level": "critical", "title": "🚨 Требуется обязательная пауза"}

    if remaining <= 30 * 60:
        return {"level": "orange", "title": "🟠 Найдите место для остановки"}

    if remaining <= 60 * 60:
        return {"level": "yellow", "title": "🟡 Запланируйте место для паузы"}

    return {"level": "green", "title": "🟢 Можно продолжать движение"}


def _arbzg_risk_text(arbzg_violations: list[dict]) -> str:
    """Короткое текстовое резюме риска по ArbZG на основе arbzg_violations."""
    levels = {v.get("level") for v in arbzg_violations}
    if "red" in levels:
        return "возможное нарушение (рабочее время)"
    if "yellow" in levels:
        return "предупреждение (рабочее время / ночная работа)"
    return "отсутствует"


def compute_drive_verdict(snapshot: dict) -> dict:
    """Итоговый вердикт главного экрана "🚦 Сейчас": можно ли ехать дальше.

    Возвращает {"level": "green"|"yellow"|"red", "title", "reason", "topic_id"}.
    "topic_id" — id темы из core.tacho_explanations для кнопки "📖 Почему так".
    Использует только уже посчитанные поля snapshot (warning, eu_violations,
    arbzg_violations) — не меняет и не дублирует расчёты.
    """
    warning = snapshot["warning"]
    eu_violations = snapshot["eu_violations"]
    arbzg_violations = snapshot.get("arbzg_violations", [])
    remaining = max(0.0, warning["remaining_seconds"])

    eu_red = next((v for v in eu_violations if v.get("level") == "red"), None)
    eu_yellow = next((v for v in eu_violations if v.get("level") == "yellow"), None)
    arbzg_red = next((v for v in arbzg_violations if v.get("level") == "red"), None)
    arbzg_yellow = next((v for v in arbzg_violations if v.get("level") == "yellow"), None)

    if remaining <= 0 or eu_red or arbzg_red:
        if remaining <= 0:
            reason = "Непрерывное вождение достигло лимита 4ч30м — требуется пауза не менее 45 минут."
            topic_id = "warnings"
        elif eu_red:
            reason = eu_red["text"]
            topic_id = "violations"
        else:
            reason = f"{arbzg_red['title']}: {arbzg_red['reason']}"
            topic_id = "arbzg"
        return {"level": "red", "title": "🛑 Нужно остановиться", "reason": reason, "topic_id": topic_id}

    if remaining <= 30 * 60 or eu_yellow or arbzg_yellow:
        if remaining <= 30 * 60:
            reason = "Скоро потребуется обязательный перерыв (минимум 45 минут)."
            topic_id = "warnings"
        elif eu_yellow:
            reason = eu_yellow["text"]
            topic_id = "violations"
        else:
            reason = f"{arbzg_yellow['title']}: {arbzg_yellow['reason']}"
            topic_id = "arbzg"
        return {"level": "yellow", "title": "🟡 Скоро понадобится перерыв", "reason": reason, "topic_id": topic_id}

    return {
        "level": "green",
        "title": "✅ Можно ехать дальше",
        "reason": "Нарушений по EU 561 и ArbZG не обнаружено.",
        "topic_id": None,
    }


def generate_recommendation(remaining_seconds: float, arbzg_violations: list[dict]) -> dict:
    """Итоговый блок "🤖 Рекомендация".

    Возвращает {"level", "title", "can_drive", "next_break", "arbzg_risk"}.
    """
    remaining = max(0.0, remaining_seconds)
    drive_rec = classify_drive_recommendation(remaining)

    if remaining <= 0:
        can_drive = "0 минут — требуется пауза"
        next_break = "сейчас"
    else:
        can_drive = _format_duration(remaining)
        recommended_in = max(0.0, remaining - RECOMMENDED_BREAK_BUFFER_SEC)
        next_break = "сейчас" if recommended_in <= 0 else f"через {_format_duration(recommended_in)}"

    return {
        "level": drive_rec["level"],
        "title": drive_rec["title"],
        "can_drive": can_drive,
        "next_break": next_break,
        "arbzg_risk": _arbzg_risk_text(arbzg_violations),
    }
