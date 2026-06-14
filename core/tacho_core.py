"""Tacho Copilot AI — базовое ядро состояния WorkTime/Tachograph.

ВАЖНО: это НЕ официальный тахограф и НЕ замена юридическому учёту времени.
Это упрощённый информационный помощник. Сверяйся с тахографом и
официальными правилами. Окончательная ответственность — на водителе.

Источник: D:\\ADR\\PROMT\\adr-copilot\\runtime\\data_adr.py
(new_worktime_state, _normalize_worktime_state, close_current_segment,
switch_work_status, start_shift, calculate_today_totals, _reset_if_new_day,
_save_day_to_history, _day_entry_for_today, worktime_snapshot) — перенесено
и адаптировано:
  - убраны поля "gps" и "tachograph_sync" (см. ограничения этого шага);
  - функции принимают опциональный now_ts вместо вызова time.time() напрямую
    (упрощает тестирование);
  - имена функций/состояния переименованы под новый продукт.

Только чистая Python-логика, без aiogram/Telegram/handlers/keyboards/storage.
"""

import time
from datetime import date, timedelta

from core.tacho_rules import (
    WORKTIME_HISTORY_DAYS,
    WEEKLY_REST_REDUCED_SEC,
    CONTINUOUS_DRIVE_LIMIT_SEC,
    DAILY_DRIVE_NORMAL_SEC,
    DAILY_DRIVE_EXTENDED_SEC,
    WEEKLY_DRIVE_LIMIT_SEC,
    TWO_WEEK_DRIVE_LIMIT_SEC,
    MAX_EXTENDED_DRIVING_DAYS_PER_WEEK,
    DAILY_WORK_WARNING_SEC,
    DAILY_WORK_LIMIT_SEC,
)
from core.tacho_rest import classify_daily_rest, classify_weekly_rest
from core.tacho_breaks import classify_break_sequence
from core.tacho_daynight import split_day_night_seconds
from core.tacho_warnings import get_warning_status
from core.tacho_arbzg import (
    classify_daily_working_time,
    classify_night_work,
    detect_arbzg_violations,
)
from core.tacho_gps import gps_snapshot, new_gps_state, normalize_gps_state


# Допустимые значения current_status (None = вне смены)
STATUSES = ("driving", "work", "availability", "break", "rest")


def _today() -> str:
    return date.today().isoformat()


def new_tacho_state() -> dict:
    """Начальное состояние рабочего времени для нового пользователя."""
    return {
        "current_status": None,      # None | driving | work | availability | break | rest
        "status_started_at": None,   # timestamp, когда начался текущий статус
        "shift_started_at": None,    # timestamp начала текущей смены
        "shift_ended_at": None,      # timestamp конца смены (после "Конец смены")
        "date": None,                # дата (YYYY-MM-DD), к которой относятся счётчики
        "segments": [],              # завершённые отрезки сегодня: {status, start, end, duration_seconds}
        "daily_totals": {
            "driving_seconds": 0,
            "other_work_seconds": 0,
            "availability_seconds": 0,
            "break_seconds": 0,
            "rest_seconds": 0,
            "day_seconds": 0,
            "night_seconds": 0,
        },
        "continuous_driving_seconds": 0,  # вождение без перерыва (накоплено, завершённые отрезки)
        "last_rest_block": None,          # последний завершённый блок "Отдых": {duration_seconds, ended_at}
        "last_weekly_rest_block": None,   # последний завершённый блок "Отдых" >=24ч (недельный отдых)
        "break_blocks": [],               # незавершённый цикл перерывов (секунды) для split break 15+30
        "last_break_status": None,        # последняя классификация паузы: {level, label, ...}
        "history": [],                    # завершённые сводки по дням (последние WORKTIME_HISTORY_DAYS)
        "gps": new_gps_state(),           # состояние GPS (см. core.tacho_gps)
    }


def normalize_tacho_state(state: dict) -> None:
    """Дополнить состояние недостающими полями значениями по умолчанию (на месте).

    Нужно, чтобы данные, сохранённые более ранней версией структуры (без
    некоторых новых полей), не ломали расчёты.
    """
    defaults = new_tacho_state()
    for key, default in defaults.items():
        if key not in state:
            state[key] = default
    for key, default in defaults["daily_totals"].items():
        state["daily_totals"].setdefault(key, default)
    for h in state["history"]:
        h.setdefault("availability_seconds", 0)
        h.setdefault("day_seconds", 0)
        h.setdefault("night_seconds", 0)
    normalize_gps_state(state["gps"])


def _save_day_to_history(state: dict) -> None:
    """Сохранить (или обновить) итоги дня state['date'] в истории."""
    if state["date"] is None:
        return
    totals = calculate_today_totals(state)
    entry = {
        "date": state["date"],
        "driving_seconds": totals["driving_seconds"],
        "other_work_seconds": totals["other_work_seconds"],
        "availability_seconds": totals["availability_seconds"],
        "break_seconds": totals["break_seconds"],
        "rest_seconds": totals["rest_seconds"],
        "day_seconds": totals["day_seconds"],
        "night_seconds": totals["night_seconds"],
        "shift_started_at": state["shift_started_at"],
        "shift_ended_at": state["shift_ended_at"],
    }
    # Заменяем запись за этот день, если она уже есть (повторное завершение
    # смены в течение того же дня не создаёт дубликат).
    state["history"] = [h for h in state["history"] if h["date"] != state["date"]]
    state["history"].insert(0, entry)
    state["history"].sort(key=lambda h: h["date"], reverse=True)
    state["history"] = state["history"][:WORKTIME_HISTORY_DAYS]


def _reset_if_new_day(state: dict, now_ts: float | None = None) -> None:
    """Если наступил новый день — заархивировать вчера (если не сделано) и обнулить счётчики."""
    today = _today()
    if state["date"] != today:
        if state["date"] is not None:
            # Если день не был явно завершён через "Конец смены" (например,
            # смена идёт через полночь), фиксируем его в истории автоматически.
            if not any(h["date"] == state["date"] for h in state["history"]):
                _save_day_to_history(state)
        state["date"] = today
        state["segments"] = []
        state["daily_totals"] = {
            "driving_seconds": 0,
            "other_work_seconds": 0,
            "availability_seconds": 0,
            "break_seconds": 0,
            "rest_seconds": 0,
            "day_seconds": 0,
            "night_seconds": 0,
        }
        state["continuous_driving_seconds"] = 0
        state["break_blocks"] = []
        state["shift_started_at"] = None
        state["shift_ended_at"] = None
        if state["current_status"] is not None:
            # Активность продолжается через полночь — новый день начинается
            # "сейчас" (часть времени до полуночи уже учтена в истории).
            now = now_ts if now_ts is not None else time.time()
            state["status_started_at"] = now
            state["shift_started_at"] = now
        else:
            state["status_started_at"] = None


def close_current_segment(state: dict, now_ts: float | None = None) -> None:
    """Закрыть текущий незавершённый отрезок времени и добавить его в счётчики.

    Если статус не задан или отрезок не начат — ничего не делает.
    """
    if state["current_status"] is None or not state["status_started_at"]:
        return
    end_time = now_ts if now_ts is not None else time.time()
    start = state["status_started_at"]
    duration = max(0.0, end_time - start)
    status = state["current_status"]

    state["segments"].append({
        "status": status,
        "start": start,
        "end": end_time,
        "duration_seconds": duration,
    })

    if status == "driving":
        state["daily_totals"]["driving_seconds"] += duration
        state["continuous_driving_seconds"] += duration
    elif status == "work":
        state["daily_totals"]["other_work_seconds"] += duration
    elif status == "availability":
        state["daily_totals"]["availability_seconds"] += duration

    if status in ("driving", "work", "availability"):
        split = split_day_night_seconds(start, end_time)
        state["daily_totals"]["day_seconds"] += split["day_seconds"]
        state["daily_totals"]["night_seconds"] += split["night_seconds"]

    if status == "break":
        state["daily_totals"]["break_seconds"] += duration
        state["break_blocks"].append(duration)
        last_break_status = classify_break_sequence(state["break_blocks"])
        state["last_break_status"] = last_break_status
        if last_break_status and last_break_status["level"] in ("full45", "split_15_30"):
            # Требование выполнено -> начинаем новый цикл отслеживания паузы.
            state["break_blocks"] = []
    elif status == "rest":
        state["daily_totals"]["rest_seconds"] += duration
        state["last_rest_block"] = {"duration_seconds": duration, "ended_at": end_time}
        if duration >= WEEKLY_REST_REDUCED_SEC:
            state["last_weekly_rest_block"] = {"duration_seconds": duration, "ended_at": end_time}
        # Длительный отдых сбрасывает накопленный цикл перерывов.
        state["break_blocks"] = []

    state["status_started_at"] = None


def _start_shift(state: dict, now_ts: float) -> None:
    """Отметить начало смены (если она ещё не начата сегодня)."""
    if state["shift_started_at"] is None:
        state["shift_started_at"] = now_ts
        state["shift_ended_at"] = None


def switch_tacho_status(state: dict, new_status: str | None, now_ts: float | None = None) -> None:
    """Переключить текущую активность водителя.

    new_status: "driving" | "work" | "availability" | "break" | "rest" | "off"/None (конец смены)
    Закрывает предыдущий отрезок и начинает новый (кроме "off" — конец смены).
    "off"/None сразу сохраняет итоги дня в историю.
    """
    normalize_tacho_state(state)
    now = now_ts if now_ts is not None else time.time()
    _reset_if_new_day(state, now)

    close_current_segment(state, now)

    # Перерыв и отдых прерывают непрерывное вождение (счётчик начинается заново).
    if new_status in ("break", "rest"):
        state["continuous_driving_seconds"] = 0

    if new_status == "off" or new_status is None:
        state["shift_ended_at"] = now
        state["status_started_at"] = None
        state["current_status"] = None
        _save_day_to_history(state)
    else:
        _start_shift(state, now)
        state["status_started_at"] = now
        state["current_status"] = new_status


def calculate_today_totals(state: dict, now_ts: float | None = None) -> dict:
    """Накопленные суммы за сегодня, включая текущий незавершённый отрезок."""
    now = now_ts if now_ts is not None else time.time()

    drive = state["daily_totals"]["driving_seconds"]
    other = state["daily_totals"]["other_work_seconds"]
    avail = state["daily_totals"]["availability_seconds"]
    brk = state["daily_totals"]["break_seconds"]
    rest = state["daily_totals"]["rest_seconds"]
    day_time = state["daily_totals"]["day_seconds"]
    night_time = state["daily_totals"]["night_seconds"]
    cont_drive = state["continuous_driving_seconds"]

    if state["current_status"] is not None and state["status_started_at"]:
        elapsed = now - state["status_started_at"]
        if state["current_status"] == "driving":
            drive += elapsed
            cont_drive += elapsed
        elif state["current_status"] == "work":
            other += elapsed
        elif state["current_status"] == "availability":
            avail += elapsed
        elif state["current_status"] == "break":
            brk += elapsed
        elif state["current_status"] == "rest":
            rest += elapsed

        if state["current_status"] in ("driving", "work", "availability"):
            split = split_day_night_seconds(state["status_started_at"], now)
            day_time += split["day_seconds"]
            night_time += split["night_seconds"]

    return {
        "driving_seconds": drive,
        "other_work_seconds": other,
        "availability_seconds": avail,
        "break_seconds": brk,
        "rest_seconds": rest,
        "day_seconds": day_time,
        "night_seconds": night_time,
        "working_time_seconds": drive + other,
        "continuous_driving_seconds": cont_drive,
        "shift_started_at": state["shift_started_at"],
        "shift_ended_at": state["shift_ended_at"],
        "date": state["date"],
    }


def _day_entry_for_today(state: dict, now_ts: float | None = None) -> dict:
    """Текущий (незавершённый) день в виде записи истории."""
    totals = calculate_today_totals(state, now_ts)
    return {
        "date": state["date"],
        "driving_seconds": totals["driving_seconds"],
        "other_work_seconds": totals["other_work_seconds"],
        "availability_seconds": totals["availability_seconds"],
        "break_seconds": totals["break_seconds"],
        "rest_seconds": totals["rest_seconds"],
        "day_seconds": totals["day_seconds"],
        "night_seconds": totals["night_seconds"],
        "shift_started_at": totals["shift_started_at"],
        "shift_ended_at": totals["shift_ended_at"],
    }


def _daily_entries_by_date(state: dict, now_ts: float | None = None) -> dict:
    """Словарь {дата: итоги дня}, объединяющий историю и текущий день."""
    entries = {h["date"]: h for h in state["history"]}
    if state["date"] is not None:
        entries[state["date"]] = _day_entry_for_today(state, now_ts)
    return entries


def _week_dates(d: date) -> list[str]:
    """Список дат (ISO) понедельник..воскресенье недели, содержащей дату d."""
    monday = d - timedelta(days=d.weekday())
    return [(monday + timedelta(days=i)).isoformat() for i in range(7)]


def calculate_week_totals(state: dict, now_ts: float | None = None) -> dict:
    """Итоги текущей (Пн-Вс) недели: история + текущий незавершённый день."""
    entries = _daily_entries_by_date(state, now_ts)
    today = date.fromisoformat(state["date"]) if state["date"] else date.today()
    week_dates = _week_dates(today)

    driving = 0.0
    working = 0.0
    extended_days = 0
    days = []
    for d in week_dates:
        e = entries.get(d)
        drive_s = e["driving_seconds"] if e else 0.0
        other_s = e["other_work_seconds"] if e else 0.0
        driving += drive_s
        working += drive_s + other_s
        # "Расширенный" день вождения = вождение БОЛЬШЕ 9ч
        if drive_s > DAILY_DRIVE_NORMAL_SEC:
            extended_days += 1
        days.append({
            "date": d,
            "driving_seconds": drive_s,
            "working_time_seconds": drive_s + other_s,
        })

    return {
        "driving_seconds": driving,
        "working_time_seconds": working,
        "extended_driving_days": extended_days,
        "days": days,
    }


def calculate_two_week_totals(state: dict, now_ts: float | None = None) -> dict:
    """Суммарное вождение за последние 14 календарных дней (включая сегодня)."""
    entries = _daily_entries_by_date(state, now_ts)
    today = date.fromisoformat(state["date"]) if state["date"] else date.today()

    driving = 0.0
    for i in range(14):
        d = (today - timedelta(days=i)).isoformat()
        e = entries.get(d)
        if e:
            driving += e["driving_seconds"]

    return {"driving_seconds": driving}


def _format_duration(seconds: float) -> str:
    """Например: 4500 -> '1ч 15м', 1800 -> '30м'."""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h == 0:
        return f"{m}м"
    return f"{h}ч {m:02d}м"


def detect_tacho_violations(snapshot: dict) -> list[dict]:
    """Список предупреждений/возможных нарушений: [{level, text}, ...].

    Ожидает snapshot из tacho_snapshot() (поля "today", "week", "two_week").

    Формулировки намеренно осторожные (Safety Rule): "Возможное нарушение",
    "Предупреждение", "Сверьтесь с тахографом" — никогда "вы нарушили закон" /
    "это незаконно" / "вы в безопасности по закону".
    """
    items: list[dict] = []

    today_totals = snapshot["today"]
    week_totals = snapshot["week"]
    two_week_totals = snapshot["two_week"]

    cont = today_totals["continuous_driving_seconds"]
    drive = today_totals["driving_seconds"]
    work = today_totals["working_time_seconds"]
    week_drive = week_totals["driving_seconds"]
    two_week_drive = two_week_totals["driving_seconds"]

    if cont > CONTINUOUS_DRIVE_LIMIT_SEC:
        items.append({
            "level": "red",
            "text": f"Возможное нарушение: непрерывное вождение {_format_duration(cont)} "
                    f"превышает 4ч30м. Требуется перерыв (≈45 мин). Сверьтесь с тахографом.",
        })
    elif cont >= CONTINUOUS_DRIVE_LIMIT_SEC - 30 * 60:
        items.append({
            "level": "yellow",
            "text": f"Предупреждение: непрерывное вождение {_format_duration(cont)}, "
                    f"скоро потребуется перерыв (лимит 4ч30м).",
        })

    if drive > DAILY_DRIVE_EXTENDED_SEC:
        items.append({
            "level": "red",
            "text": f"Возможное нарушение: вождение за день {_format_duration(drive)} "
                    f"превышает 10ч. Сверьтесь с тахографом и правилами EU 561/2006.",
        })
    elif drive > DAILY_DRIVE_NORMAL_SEC:
        items.append({
            "level": "yellow",
            "text": f"Предупреждение: вождение за день {_format_duration(drive)} "
                    f"превышает 9ч (расширенный день, допускается не более "
                    f"{MAX_EXTENDED_DRIVING_DAYS_PER_WEEK} раз в неделю).",
        })

    if work > DAILY_WORK_LIMIT_SEC:
        items.append({
            "level": "red",
            "text": f"Возможное нарушение: рабочее время сегодня {_format_duration(work)} "
                    f"превышает 10ч.",
        })
    elif work > DAILY_WORK_WARNING_SEC:
        items.append({
            "level": "yellow",
            "text": f"Предупреждение: рабочее время сегодня {_format_duration(work)} "
                    f"превышает 8ч.",
        })

    if week_drive > WEEKLY_DRIVE_LIMIT_SEC:
        items.append({
            "level": "red",
            "text": f"Возможное нарушение: вождение за неделю {_format_duration(week_drive)} "
                    f"превышает 56ч.",
        })

    if two_week_drive > TWO_WEEK_DRIVE_LIMIT_SEC:
        items.append({
            "level": "red",
            "text": f"Возможное нарушение: вождение за 2 недели {_format_duration(two_week_drive)} "
                    f"превышает 90ч.",
        })

    if week_totals["extended_driving_days"] > MAX_EXTENDED_DRIVING_DAYS_PER_WEEK:
        items.append({
            "level": "yellow",
            "text": f"Предупреждение: дней с вождением >9ч на этой неделе — "
                    f"{week_totals['extended_driving_days']} "
                    f"(допускается не более {MAX_EXTENDED_DRIVING_DAYS_PER_WEEK}).",
        })

    if not items:
        items.append({"level": "green", "text": "По отслеживаемым данным нарушений не обнаружено."})

    return items


def tacho_snapshot(state: dict, now_ts: float | None = None) -> dict:
    """Полная картина "сейчас": статус, итоги дня/недели/2 недель,
    предупреждение по вождению, классификация последнего отдыха/перерыва,
    список возможных нарушений.

    Не изменяет сохранённое состояние, кроме служебной нормализации/архивации
    при смене дня (безопасно вызывать для отображения).
    """
    now = now_ts if now_ts is not None else time.time()
    normalize_tacho_state(state)
    _reset_if_new_day(state, now)

    today_totals = calculate_today_totals(state, now)
    week_totals = calculate_week_totals(state, now)
    two_week_totals = calculate_two_week_totals(state, now)
    warning = get_warning_status(today_totals["continuous_driving_seconds"])

    daily_rest = None
    if state["last_rest_block"] is not None:
        daily_rest = classify_daily_rest(state["last_rest_block"]["duration_seconds"])

    weekly_rest = None
    if state["last_weekly_rest_block"] is not None:
        weekly_rest = classify_weekly_rest(state["last_weekly_rest_block"]["duration_seconds"])

    snapshot = {
        "status": state["current_status"],
        "date": state["date"],
        "today": today_totals,
        "week": week_totals,
        "two_week": two_week_totals,
        "warning": warning,
        "daily_rest": daily_rest,
        "weekly_rest": weekly_rest,
        "break_status": state["last_break_status"],
    }

    # 🇪🇺 EU 561 — слой вождения/отдыха (как раньше).
    eu_violations = detect_tacho_violations(snapshot)

    # 🇩🇪 ArbZG — независимый слой рабочего времени/ночной работы.
    working_time = today_totals["working_time_seconds"]
    night_seconds = today_totals["night_seconds"]
    arbzg_violations = detect_arbzg_violations(working_time, night_seconds)

    snapshot["arbzg"] = {
        "daily_work": classify_daily_working_time(working_time),
        "night_work": classify_night_work(night_seconds),
        "violations": arbzg_violations,
    }

    snapshot["eu_violations"] = eu_violations
    snapshot["arbzg_violations"] = arbzg_violations

    # Обратная совместимость: старое поле "violations" = только EU 561 слой
    # (формат {level, text}, как и раньше; arbzg_violations имеют другой
    # формат {level, title, reason, action} и не объединяются сюда).
    snapshot["violations"] = eu_violations

    # 📍 GPS — только данные, без вычисления движения/маршрутов/статусов.
    snapshot["gps"] = gps_snapshot(state["gps"])

    return snapshot
