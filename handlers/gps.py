"""Приём геолокации Telegram и экран "📍 GPS" Tacho Copilot AI.

Использует:
- core.tacho_core (switch_tacho_status, tacho_snapshot)
- core.tacho_gps (update_gps_position)
- storage.users (load_users, save_users, get_user)
- keyboards.gps_kb (gps_kb, movement_confirm_kb)

Приём/сохранение координат в gps state (см. core/tacho_gps.py), их отображение,
а также два сценария подтверждения от водителя:
- confirmed_movement (статус != "Вождение") -> спросить про переключение на "Вождение";
- устойчивая остановка после движения (статус == "Вождение") -> спросить, что сейчас.
Переключение статуса происходит ТОЛЬКО после явного ответа водителя.
Новые клавиатуры здесь не создаются (кроме keyboards/gps_kb.py).

ЗАПРЕЩЕНО:
- автоматически переключать статус без ответа водителя;
- создавать нарушения, менять EU 561 / ArbZG / Dashboard.
"""

import logging
import time

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message

from core.tacho_core import switch_tacho_status, tacho_snapshot
from core.tacho_gps import (
    STOP_DURATION_SEC,
    _haversine_m,
    update_gps_position,
    update_movement_tracking,
)
from keyboards.gps_kb import gps_kb, movement_confirm_kb, stop_confirm_kb
from storage.users import get_user, load_users, save_users

logger = logging.getLogger(__name__)

router = Router()


def _should_prompt_movement(tacho_state: dict, gps: dict) -> bool:
    """Решить, нужно ли спросить про переключение на "Вождение", и обновить anti-spam флаг."""
    movement_status = gps["movement_status"]
    gps_state = tacho_state["gps"]

    if movement_status == "stationary":
        gps_state["prompted_movement"] = False
        return False

    if (
        movement_status == "confirmed_movement"
        and tacho_state["current_status"] != "driving"
        and not gps_state.get("prompted_movement")
    ):
        gps_state["prompted_movement"] = True
        return True

    return False


def _format_movement_prompt() -> str:
    """Текст вопроса о переключении статуса на "Вождение" при подтверждённом движении."""
    return "\n".join([
        "🚛 Похоже, вы начали движение.",
        "Переключить статус на «Вождение»?",
        "",
        "📍 По данным GPS. Подтвердите вручную.",
        "Официальным источником остаётся тахограф.",
    ])


def _should_prompt_stop(tacho_state: dict, gps_state: dict, now_ts: float | None = None) -> bool:
    """Решить, нужно ли спросить "Вы остановились?", и обновить anti-spam флаг."""
    now = now_ts if now_ts is not None else time.time()

    if tacho_state["current_status"] != "driving":
        return False

    stationary_since = gps_state.get("stationary_since")
    if stationary_since is None:
        return False

    if gps_state.get("prompted_stop"):
        return False

    if now - stationary_since < STOP_DURATION_SEC:
        return False

    gps_state["prompted_stop"] = True
    return True


def _format_stop_prompt() -> str:
    """Текст вопроса о статусе после устойчивой остановки."""
    return "🅿️ Вы остановились. Что сейчас?"


def _log_speed_calculation(gps_state: dict, gps_snapshot_data: dict) -> None:
    """Диагностика расчёта скорости: timestamps, дельты, дистанции, формула."""
    points = gps_state["last_points"]
    timestamps = [p["ts"] for p in points]

    logger.info("SPEED CALC: num_points=%d timestamps=%s", len(points), [round(t, 1) for t in timestamps])

    if len(points) < 2:
        logger.info("SPEED CALC: <2 points, speed calculation skipped")
        return

    time_deltas_sec = [round(b - a, 2) for a, b in zip(timestamps, timestamps[1:])]
    segment_distances_m = [
        round(_haversine_m(a["lat"], a["lon"], b["lat"], b["lon"]), 2)
        for a, b in zip(points, points[1:])
    ]
    logger.info("SPEED CALC: time_deltas_sec=%s", time_deltas_sec)
    logger.info("SPEED CALC: segment_distances_m=%s", segment_distances_m)

    distance_m = gps_snapshot_data["distance_window_m"]
    duration_sec = timestamps[-1] - timestamps[0]
    distance_km = distance_m / 1000.0
    hours = duration_sec / 3600.0
    formula_speed_kmh = (distance_km / hours) if hours > 0 else 0.0

    logger.info(
        "SPEED CALC: distance_window_m=%s duration_sec=%.2f distance_km=%.6f hours=%.6f",
        distance_m, duration_sec, distance_km, hours,
    )
    logger.info(
        "SPEED CALC: formula speed_kmh = distance_km / hours = %.4f vs gps_snapshot avg_speed_kmh=%s",
        formula_speed_kmh, gps_snapshot_data["avg_speed_kmh"],
    )


async def _handle_location(message: Message) -> None:
    """Сохранить координаты из Message.location в gps state пользователя."""
    location = message.location

    logger.info(
        "GPS handler reached: user_id=%s has_lat=%s has_lon=%s "
        "horizontal_accuracy=%s live_period=%s lat=%s lon=%s",
        message.from_user.id if message.from_user else None,
        location.latitude is not None,
        location.longitude is not None,
        location.horizontal_accuracy,
        location.live_period,
        f"{location.latitude:.2f}xx" if location.latitude is not None else None,
        f"{location.longitude:.2f}xx" if location.longitude is not None else None,
    )

    users = load_users()
    user = get_user(users, message.from_user.id)
    gps_state = user["tacho_state"]["gps"]

    update_gps_position(
        gps_state,
        location.latitude,
        location.longitude,
        accuracy_m=location.horizontal_accuracy,
        ts=time.time(),
    )

    logger.info(
        "GPS pipeline: update_gps_position called, last_points count=%d, last 5 ts=%s",
        len(gps_state["last_points"]),
        [round(p["ts"], 1) for p in gps_state["last_points"][-5:]],
    )

    snapshot = tacho_snapshot(user["tacho_state"])
    movement_status = snapshot["gps"]["movement_status"]

    logger.info(
        "GPS pipeline: gps_snapshot called, movement_status=%s distance_window_m=%s avg_speed_kmh=%s",
        movement_status,
        snapshot["gps"]["distance_window_m"],
        snapshot["gps"]["avg_speed_kmh"],
    )

    _log_speed_calculation(gps_state, snapshot["gps"])

    should_prompt_movement = _should_prompt_movement(user["tacho_state"], snapshot["gps"])
    update_movement_tracking(gps_state, movement_status, ts=time.time())
    should_prompt_stop = _should_prompt_stop(user["tacho_state"], gps_state)

    save_users(users)

    await message.answer(
        "📍 GPS обновлён\n"
        "Статус: 🟢 активен\n\n"
        "Данные GPS используются только как вспомогательный сигнал.\n"
        "Официальным источником остаётся тахограф."
    )

    if should_prompt_movement:
        await message.answer(
            _format_movement_prompt(),
            reply_markup=movement_confirm_kb(),
        )

    if should_prompt_stop:
        await message.answer(
            _format_stop_prompt(),
            reply_markup=stop_confirm_kb(),
        )


@router.message(F.location)
async def on_location(message: Message) -> None:
    """Обычная геолокация или начало Live Location."""
    user_id = message.from_user.id if message.from_user else None
    logger.info("LOCATION RECEIVED")
    logger.info(f"user={user_id}")
    logger.info(f"lat={message.location.latitude}")
    logger.info(f"lon={message.location.longitude}")
    logger.info("message_type=message live_period=%s", message.location.live_period)
    logger.info("on_location: GPS handler reached, message_type=message, user_id=%s", user_id)
    await _handle_location(message)


@router.edited_message(F.location)
async def on_location_edited(message: Message) -> None:
    """Обновление Live Location (Telegram присылает как edited_message)."""
    user_id = message.from_user.id if message.from_user else None
    logger.info("LOCATION RECEIVED")
    logger.info(f"user={user_id}")
    logger.info(f"lat={message.location.latitude}")
    logger.info(f"lon={message.location.longitude}")
    logger.info("message_type=edited_message live_period=%s", message.location.live_period)
    logger.info("on_location_edited: GPS handler reached, message_type=edited_message, user_id=%s", user_id)
    await _handle_location(message)


def _format_gps_text(gps: dict, now_ts: float | None = None) -> str:
    """Текст экрана "📍 GPS": статус, время последнего обновления, точность."""
    now = now_ts if now_ts is not None else time.time()

    status_line = "🟢 активен" if gps.get("status") == "active" else "⚪ не активен"

    last_update_ts = gps.get("last_update_ts")
    if last_update_ts is None:
        last_update_line = "—"
    else:
        minutes_ago = max(0, int((now - last_update_ts) // 60))
        last_update_line = f"{minutes_ago} мин назад"

    accuracy_m = gps.get("accuracy_m")
    accuracy_line = f"{accuracy_m:.0f} м" if accuracy_m is not None else "—"

    if gps.get("status") == "active":
        movement_line = gps.get("movement_label") or "—"
        distance_m = gps.get("distance_window_m")
        distance_line = f"{distance_m:.0f} м" if distance_m is not None else "—"
        avg_speed_kmh = gps.get("avg_speed_kmh")
        speed_line = f"{avg_speed_kmh:.0f} км/ч" if avg_speed_kmh is not None else "—"
    else:
        movement_line = "—"
        distance_line = "—"
        speed_line = "—"

    return "\n".join([
        "📍 GPS",
        "",
        "Статус:",
        status_line,
        "",
        "Последнее обновление:",
        last_update_line,
        "",
        "Точность:",
        accuracy_line,
        "",
        "Движение:",
        movement_line,
        "",
        "Дистанция окна:",
        distance_line,
        "",
        "Средняя скорость:",
        speed_line,
        "",
        "Режим:",
        "только наблюдение",
        "",
        "⚠️ GPS не переключает статусы автоматически.",
        "Официальным источником остаётся тахограф.",
    ])


@router.message(F.text == "📍 GPS")
async def on_gps_text(message: Message) -> None:
    """Текстовая кнопка главного меню "📍 GPS"."""
    users = load_users()
    user = get_user(users, message.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    await message.answer(
        _format_gps_text(snapshot["gps"]),
        reply_markup=gps_kb(),
    )


@router.callback_query(F.data == "gps:refresh")
async def on_gps_refresh(callback: CallbackQuery) -> None:
    """Кнопка "🔄 Обновить" на экране GPS."""
    users = load_users()
    user = get_user(users, callback.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    try:
        await callback.message.edit_text(
            _format_gps_text(snapshot["gps"]),
            reply_markup=gps_kb(),
        )
    except TelegramBadRequest:
        pass
    await callback.answer("Обновлено")


@router.callback_query(F.data == "gps:confirm_driving")
async def on_gps_confirm_driving(callback: CallbackQuery) -> None:
    """Кнопка "✅ Да" — водитель подтвердил переключение на "Вождение"."""
    users = load_users()
    user = get_user(users, callback.from_user.id)

    switch_tacho_status(user["tacho_state"], "driving")
    save_users(users)

    try:
        await callback.message.edit_text("✅ Статус изменён\n🚛 Сейчас: Вождение")
    except TelegramBadRequest:
        pass
    await callback.answer()


@router.callback_query(F.data == "gps:decline_movement")
async def on_gps_decline_movement(callback: CallbackQuery) -> None:
    """Кнопка "❌ Нет" — статус не меняем, GPS остаётся вспомогательным сигналом."""
    users = load_users()
    user = get_user(users, callback.from_user.id)
    save_users(users)

    try:
        await callback.message.edit_text(
            "Ок, статус не изменён.\n"
            "GPS используется только как вспомогательный сигнал."
        )
    except TelegramBadRequest:
        pass
    await callback.answer()


STOP_ACTION_STATUS = {
    "gps:stop_work": "work",
    "gps:stop_availability": "availability",
    "gps:stop_break": "break",
    "gps:stop_rest": "rest",
}

STOP_STATUS_LABELS = {
    "work": "🔧 Работа",
    "availability": "⏳ Готовность",
    "break": "☕ Пауза",
    "rest": "🛌 Отдых",
}


@router.callback_query(F.data.in_(STOP_ACTION_STATUS.keys()))
async def on_gps_stop_action(callback: CallbackQuery) -> None:
    """Кнопки "🔧 Работа"/"⏳ Готовность"/"☕ Пауза"/"🛌 Отдых" после остановки."""
    new_status = STOP_ACTION_STATUS[callback.data]

    users = load_users()
    user = get_user(users, callback.from_user.id)

    switch_tacho_status(user["tacho_state"], new_status)
    save_users(users)

    try:
        await callback.message.edit_text(f"✅ Статус изменён\n{STOP_STATUS_LABELS[new_status]}")
    except TelegramBadRequest:
        pass
    await callback.answer()


@router.callback_query(F.data == "gps:stop_continue_driving")
async def on_gps_stop_continue_driving(callback: CallbackQuery) -> None:
    """Кнопка "🚛 Продолжаю движение" — статус не меняем."""
    users = load_users()
    user = get_user(users, callback.from_user.id)
    save_users(users)

    try:
        await callback.message.edit_text(
            "🚛 Продолжаем считать вождением.\n"
            "Статус не изменён."
        )
    except TelegramBadRequest:
        pass
    await callback.answer()
