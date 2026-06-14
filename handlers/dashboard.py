"""Минимальные handlers Tacho Copilot AI: /start, dashboard, разъяснения.

Использует:
- core.tacho_core (switch_tacho_status, tacho_snapshot)
- core.tacho_explanations (EXPLANATION_TOPICS, format_explanation_topic)
- storage.users (load_users, save_users, get_user)
- keyboards.dashboard_kb (main_dashboard_kb, status_inline_kb, explanation_topics_kb, back_home_kb)

Без main.py, без запуска бота, без AI/оплаты/подписок/GPS/WebApp/фото тахографа.
Новые клавиатуры здесь не создаются.
"""

import time

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message

from core.screen_state import set_current_screen
from core.tacho_core import switch_tacho_status, tacho_snapshot
from core.tacho_recommendations import compute_drive_verdict, generate_recommendation
from core.tacho_rules import (
    CONTINUOUS_DRIVE_LIMIT_SEC,
    DAILY_DRIVE_NORMAL_SEC,
    DAILY_WORK_LIMIT_SEC,
    TWO_WEEK_DRIVE_LIMIT_SEC,
    WEEKLY_DRIVE_LIMIT_SEC,
)
from core.tacho_explanations import EXPLANATION_TOPICS, format_explanation_topic
from keyboards.dashboard_kb import (
    STATUS_LABELS,
    back_home_kb,
    explanation_topics_kb,
    home_only_kb,
    main_dashboard_kb,
    main_kb,
    status_inline_kb,
    worktime_kb,
)
from keyboards.history_kb import history_kb
from handlers.feedback import router as feedback_router
from handlers.gps import router as gps_router
from handlers.history import _format_history_text, router as history_router
from handlers.violations import router as violations_router
from storage.users import get_user, load_users, save_users

router = Router()
router.include_router(feedback_router)
router.include_router(violations_router)
router.include_router(history_router)
router.include_router(gps_router)


def _fmt_duration(seconds: float) -> str:
    """Например: 4500 -> '1ч 15м', 1800 -> '30м'."""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h == 0:
        return f"{m}м"
    return f"{h}ч {m:02d}м"


def _status_label(status: str | None) -> str:
    if status is None:
        return "не в смене"
    return STATUS_LABELS.get(status, status)


def _worst_level(violations: list[dict]) -> str:
    """Самый "тяжёлый" уровень из списка нарушений ({level: red|yellow|green})."""
    levels = {v.get("level") for v in violations}
    if "red" in levels:
        return "red"
    if "yellow" in levels:
        return "yellow"
    return "green"


def _eu_status_line(eu_violations: list[dict]) -> str:
    level = _worst_level(eu_violations)
    if level == "red":
        return "🔴 Возможное нарушение EU 561"
    if level == "yellow":
        return "🟠 Предупреждение EU 561"
    return "🟢 В пределах нормы EU 561"


def _arbzg_block(snapshot: dict) -> tuple[dict | None, list[dict]]:
    """Безопасно достаёт ArbZG-данные из snapshot (с fallback, если их нет)."""
    arbzg = snapshot.get("arbzg")
    arbzg_violations = snapshot.get("arbzg_violations", [])
    return arbzg, arbzg_violations


EU_LEVEL_EMOJI = {"red": "🔴", "yellow": "🟡", "green": "🟢"}


def _level_emoji(violations: list[dict]) -> str:
    return EU_LEVEL_EMOJI.get(_worst_level(violations), "🟢")


def _recommendation_line(warning: dict, arbzg_violations: list[dict]) -> str:
    """Одна короткая строка с рекомендацией (эмодзи 🤖 + текст без уровня)."""
    title = generate_recommendation(warning["remaining_seconds"], arbzg_violations)["title"]
    text = title.split(" ", 1)[1] if " " in title else title
    return f"🤖 {text}"


def _gps_status_line(snapshot: dict) -> str:
    """Строка GPS-статуса: 🟢 активен / ⚪ не активен (только статус, без координат)."""
    gps = snapshot.get("gps", {})
    if gps.get("status") == "active":
        return "📍 GPS: 🟢 активен"
    return "📍 GPS: ⚪ не активен"


def _status_duration_seconds(tacho_state: dict, now_ts: float | None = None) -> float | None:
    """Сколько секунд водитель находится в текущем статусе (или None, если вне смены)."""
    if tacho_state["current_status"] is None or not tacho_state["status_started_at"]:
        return None
    now = now_ts if now_ts is not None else time.time()
    return max(0.0, now - tacho_state["status_started_at"])


def _format_dashboard_text(snapshot: dict, status_duration_seconds: float | None = None) -> str:
    """Компактная карточка главного экрана (Dual Compliance: EU 561 + ArbZG)."""
    today = snapshot["today"]
    warning = snapshot["warning"]
    eu_violations = snapshot["eu_violations"]
    _, arbzg_violations = _arbzg_block(snapshot)

    until_rest = max(0.0, DAILY_WORK_LIMIT_SEC - today["working_time_seconds"])
    in_status = "—" if status_duration_seconds is None else _fmt_duration(status_duration_seconds)

    return "\n".join([
        f"🚛 Сейчас: {_status_label(snapshot['status'])}",
        f"⏱ В статусе: {in_status}",
        f"☕ До паузы: {_fmt_duration(warning['remaining_seconds'])}",
        f"🛌 До отдыха: {_fmt_duration(until_rest)}",
        f"🇪🇺 EU 561: {_level_emoji(eu_violations)}",
        f"🇩🇪 ArbZG: {_level_emoji(arbzg_violations)}",
        _gps_status_line(snapshot),
        _recommendation_line(warning, arbzg_violations),
    ])


def _format_details_text(snapshot: dict) -> str:
    """Текст подробного экрана (📊 Подробнее), разделённый по EU 561 / ArbZG."""
    today = snapshot["today"]
    week = snapshot["week"]
    two_week = snapshot["two_week"]
    warning = snapshot["warning"]
    daily_rest = snapshot["daily_rest"]
    weekly_rest = snapshot["weekly_rest"]
    break_status = snapshot["break_status"]
    eu_violations = snapshot["eu_violations"]
    arbzg, arbzg_violations = _arbzg_block(snapshot)

    lines = [
        "📊 Подробная информация",
        "",
        f"Статус: {_status_label(snapshot['status'])}",
        "",
        "🇪🇺 EU 561:",
        _eu_status_line(eu_violations),
        f"• Непрерывное вождение: {_fmt_duration(today['continuous_driving_seconds'])} / {_fmt_duration(CONTINUOUS_DRIVE_LIMIT_SEC)}",
        f"• Вождение сегодня: {_fmt_duration(today['driving_seconds'])} / {_fmt_duration(DAILY_DRIVE_NORMAL_SEC)}",
        f"• Вождение за неделю: {_fmt_duration(week['driving_seconds'])} / {_fmt_duration(WEEKLY_DRIVE_LIMIT_SEC)}",
        f"• Дней с вождением >9ч: {week['extended_driving_days']}",
        f"• Вождение за 2 недели: {_fmt_duration(two_week['driving_seconds'])} / {_fmt_duration(TWO_WEEK_DRIVE_LIMIT_SEC)}",
        f"• Пауза (контроль): {warning['label']}",
        "",
        "🇩🇪 ArbZG:",
    ]
    if arbzg:
        daily_work = arbzg["daily_work"]
        night_work = arbzg["night_work"]
        lines.append(daily_work["label"])
        lines.append(f"• Рабочее время сегодня: {_fmt_duration(daily_work['used_seconds'])}")
        lines.append(night_work["label"])
        lines.append(f"• Ночная работа сегодня: {_fmt_duration(night_work['night_seconds'])}")
    else:
        lines.append("ℹ️ Данные ArbZG недоступны")

    lines += [
        "",
        "🕘 Состояния за сегодня:",
        f"• Вождение: {_fmt_duration(today['driving_seconds'])}",
        f"• Прочая работа: {_fmt_duration(today['other_work_seconds'])}",
        f"• Готовность: {_fmt_duration(today['availability_seconds'])}",
        f"• Перерыв: {_fmt_duration(today['break_seconds'])}",
        f"• Отдых: {_fmt_duration(today['rest_seconds'])}",
        f"• Рабочее время: {_fmt_duration(today['working_time_seconds'])}",
        f"• День / Ночь: {_fmt_duration(today['day_seconds'])} / {_fmt_duration(today['night_seconds'])}",
        "",
        "🛌 Отдых:",
        f"• Последний дневной отдых: {daily_rest['label'] if daily_rest else '—'}",
        f"• Последний недельный отдых: {weekly_rest['label'] if weekly_rest else '—'}",
        "",
        "☕ Пауза:",
        f"• {break_status['label'] if break_status else '—'}",
        "",
        "⚠️ Нарушения / предупреждения:",
        "",
        "🇪🇺 EU 561:",
    ]
    for v in eu_violations:
        lines.append(f"• {v['text']}")

    lines.append("")
    lines.append("🇩🇪 ArbZG:")
    if arbzg_violations:
        for v in arbzg_violations:
            lines.append(f"• {v['title']}: {v['reason']} {v['action']}")
    else:
        lines.append("• Данные недоступны")

    return "\n".join(lines)


def _worktime_warnings_lines(snapshot: dict) -> list[str]:
    """Список строк предупреждений для экрана "🕘 Рабочее время" (или ["Нет"])."""
    eu_violations = snapshot["eu_violations"]
    _, arbzg_violations = _arbzg_block(snapshot)

    lines = []
    for v in eu_violations:
        if v.get("level") in ("red", "yellow"):
            emoji = "🔴" if v["level"] == "red" else "🟡"
            lines.append(f"{emoji} {v['text']}")
    for v in arbzg_violations:
        if v.get("level") in ("red", "yellow"):
            emoji = "🔴" if v["level"] == "red" else "🟡"
            lines.append(f"{emoji} {v['title']}")

    if not lines:
        return ["Нет"]
    return lines


def _format_worktime_text(snapshot: dict, status_duration_seconds: float | None = None) -> str:
    """Карточка экрана "🕘 Рабочее время": ключевые цифры для водителя за 3 секунды."""
    today = snapshot["today"]
    week = snapshot["week"]
    warning = snapshot["warning"]

    daily_remaining = max(0.0, DAILY_DRIVE_NORMAL_SEC - today["driving_seconds"])

    lines = [
        "🕘 РАБОЧЕЕ ВРЕМЯ",
        "",
        "🚚 Вождение сегодня:",
        _fmt_duration(today["driving_seconds"]),
        "",
        "⏳ До паузы:",
        _fmt_duration(warning["remaining_seconds"]),
        "",
        "☕ Осталось вождения сегодня:",
        _fmt_duration(daily_remaining),
        "",
        "📅 Вождение за неделю:",
        f"{_fmt_duration(week['driving_seconds'])} / {_fmt_duration(WEEKLY_DRIVE_LIMIT_SEC)}",
        "",
        "📊 Статус:",
        _status_label(snapshot["status"]),
        "",
        "⚠️ Предупреждения:",
    ]
    lines += _worktime_warnings_lines(snapshot)

    return "\n".join(lines)


def _format_main_text(snapshot: dict, status_duration_seconds: float | None = None) -> str:
    """Главный экран "🚦 Сейчас": вердикт + причина + ключевые цифры (v1.0)."""
    week = snapshot["week"]
    warning = snapshot["warning"]
    eu_violations = snapshot["eu_violations"]
    _, arbzg_violations = _arbzg_block(snapshot)

    verdict = compute_drive_verdict(snapshot)
    in_status = "—" if status_duration_seconds is None else _fmt_duration(status_duration_seconds)

    return "\n".join([
        "🚦 СЕЙЧАС",
        "",
        verdict["title"],
        verdict["reason"],
        "",
        f"🚛 Статус: {_status_label(snapshot['status'])} — {in_status}",
        f"⏳ До обязательного перерыва: {_fmt_duration(warning['remaining_seconds'])}",
        f"📅 Неделя: {_fmt_duration(week['driving_seconds'])} / {_fmt_duration(WEEKLY_DRIVE_LIMIT_SEC)}",
        "",
        f"🇪🇺 EU 561: {_level_emoji(eu_violations)}   🇩🇪 ArbZG: {_level_emoji(arbzg_violations)}",
    ])


def _format_violations_text(snapshot: dict) -> str:
    """Экран "⚠️ Детали": список текущих предупреждений/нарушений EU 561 + ArbZG."""
    eu_violations = snapshot["eu_violations"]
    _, arbzg_violations = _arbzg_block(snapshot)

    lines = ["⚠️ НАРУШЕНИЯ И ПРЕДУПРЕЖДЕНИЯ", "", "🇪🇺 EU 561:"]
    for v in eu_violations:
        lines.append(f"• {v['text']}")

    lines.append("")
    lines.append("🇩🇪 ArbZG:")
    if arbzg_violations:
        for v in arbzg_violations:
            lines.append(f"• {v['title']}: {v['reason']} {v['action']}")
    else:
        lines.append("• Нет предупреждений")

    return "\n".join(lines)


def _format_explanation_list_text() -> str:
    return "❓ Разъяснение\n\nВыбери тему:"


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    """Обработка /start: загрузить/создать пользователя и показать dashboard."""
    users = load_users()
    user = get_user(users, message.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    status_duration = _status_duration_seconds(user["tacho_state"])
    set_current_screen(message.from_user.id, "main")

    await message.answer(
        "🚛 Tacho Copilot AI готов к работе.",
        reply_markup=main_dashboard_kb(),
    )
    await message.answer(
        _format_main_text(snapshot, status_duration),
        reply_markup=main_kb(snapshot["status"]),
    )


@router.message(F.text == "🚦 Сейчас")
async def on_main_text(message: Message) -> None:
    """Текстовая кнопка главного меню "🚦 Сейчас" — главный экран-вердикт (v1.0)."""
    users = load_users()
    user = get_user(users, message.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    status_duration = _status_duration_seconds(user["tacho_state"])
    set_current_screen(message.from_user.id, "main")
    await message.answer(
        _format_main_text(snapshot, status_duration),
        reply_markup=main_kb(snapshot["status"]),
    )


@router.message(F.text == "🕘 Рабочее время")
async def on_worktime_text(message: Message) -> None:
    """Текстовая кнопка главного меню "🕘 Рабочее время"."""
    users = load_users()
    user = get_user(users, message.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    status_duration = _status_duration_seconds(user["tacho_state"])
    set_current_screen(message.from_user.id, "worktime")
    await message.answer(
        _format_worktime_text(snapshot, status_duration),
        reply_markup=worktime_kb(snapshot["status"]),
    )


@router.callback_query(F.data.startswith("worktime:"))
async def on_worktime_callback(callback: CallbackQuery) -> None:
    """Обработка кнопок экрана "🕘 Рабочее время": статусы, разъяснение, история, обновить."""
    action = callback.data.split(":", 1)[1]

    users = load_users()
    user = get_user(users, callback.from_user.id)

    if action == "explain":
        save_users(users)
        try:
            await callback.message.edit_text(
                _format_explanation_list_text(),
                reply_markup=explanation_topics_kb(),
            )
        except TelegramBadRequest:
            pass
        await callback.answer()
        return

    if action == "history":
        snapshot = tacho_snapshot(user["tacho_state"])
        save_users(users)
        try:
            await callback.message.edit_text(
                _format_history_text(snapshot),
                reply_markup=history_kb(),
            )
        except TelegramBadRequest:
            pass
        await callback.answer()
        return

    if action == "refresh":
        snapshot = tacho_snapshot(user["tacho_state"])
        status_duration = _status_duration_seconds(user["tacho_state"])
        save_users(users)
        try:
            await callback.message.edit_text(
                _format_worktime_text(snapshot, status_duration),
                reply_markup=worktime_kb(snapshot["status"]),
            )
        except TelegramBadRequest:
            pass
        await callback.answer("Обновлено")
        return

    switch_tacho_status(user["tacho_state"], action)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    status_duration = _status_duration_seconds(user["tacho_state"])
    try:
        await callback.message.edit_text(
            _format_worktime_text(snapshot, status_duration),
            reply_markup=worktime_kb(snapshot["status"]),
        )
    except TelegramBadRequest:
        pass
    await callback.answer()


@router.message(F.text == "📊 Подробнее")
async def on_details_text(message: Message) -> None:
    """Текстовая кнопка главного меню "📊 Подробнее"."""
    users = load_users()
    user = get_user(users, message.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    set_current_screen(message.from_user.id, "details")
    await message.answer(
        _format_details_text(snapshot),
        reply_markup=back_home_kb(),
    )


@router.callback_query(F.data.startswith("tacho:"))
async def on_tacho_callback(callback: CallbackQuery) -> None:
    """Обработка tacho:<status> и tacho:details."""
    action = callback.data.split(":", 1)[1]

    users = load_users()
    user = get_user(users, callback.from_user.id)

    if action == "details":
        snapshot = tacho_snapshot(user["tacho_state"])
        save_users(users)
        await callback.message.edit_text(
            _format_details_text(snapshot),
            reply_markup=back_home_kb(),
        )
        await callback.answer()
        return

    if action == "refresh":
        snapshot = tacho_snapshot(user["tacho_state"])
        status_duration = _status_duration_seconds(user["tacho_state"])
        save_users(users)
        try:
            await callback.message.edit_text(
                _format_dashboard_text(snapshot, status_duration),
                reply_markup=status_inline_kb(snapshot["status"]),
            )
        except TelegramBadRequest:
            pass
        await callback.answer("Обновлено")
        return

    switch_tacho_status(user["tacho_state"], action)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    status_duration = _status_duration_seconds(user["tacho_state"])
    await callback.message.edit_text(
        _format_dashboard_text(snapshot, status_duration),
        reply_markup=status_inline_kb(snapshot["status"]),
    )
    await callback.answer()


@router.message(F.text == "❓ Разъяснение")
async def on_explain_text(message: Message) -> None:
    """Текстовая кнопка главного меню "❓ Разъяснение"."""
    set_current_screen(message.from_user.id, "explain")
    await message.answer(
        _format_explanation_list_text(),
        reply_markup=explanation_topics_kb(),
    )


@router.callback_query(F.data.startswith("explain:"))
async def on_explain_callback(callback: CallbackQuery) -> None:
    """Обработка explain:list и explain:<topic_id>."""
    topic_id = callback.data.split(":", 1)[1]
    set_current_screen(callback.from_user.id, "explain")

    if topic_id == "list":
        await callback.message.edit_text(
            _format_explanation_list_text(),
            reply_markup=explanation_topics_kb(),
        )
        await callback.answer()
        return

    if topic_id not in EXPLANATION_TOPICS:
        await callback.answer("Тема пока недоступна.", show_alert=True)
        return

    await callback.message.edit_text(
        format_explanation_topic(topic_id),
        reply_markup=back_home_kb(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("main:"))
async def on_main_callback(callback: CallbackQuery) -> None:
    """Обработка кнопок главного экрана "🚦 Сейчас" (v1.0)."""
    action = callback.data.split(":", 1)[1]

    users = load_users()
    user = get_user(users, callback.from_user.id)

    if action == "why":
        snapshot = tacho_snapshot(user["tacho_state"])
        verdict = compute_drive_verdict(snapshot)
        save_users(users)
        if verdict["topic_id"] is None:
            text = (
                "📖 ПОЧЕМУ ТАК\n\n"
                f"{verdict['reason']}\n\n"
                "Можно продолжать в текущем статусе. Бот предупредит, "
                "когда приблизится обязательный перерыв или другой лимит."
            )
        else:
            text = f"📖 {verdict['reason']}\n\n{format_explanation_topic(verdict['topic_id'])}"
        try:
            await callback.message.edit_text(
                text,
                reply_markup=home_only_kb(),
            )
        except TelegramBadRequest:
            pass
        await callback.answer()
        return

    if action == "violations":
        snapshot = tacho_snapshot(user["tacho_state"])
        save_users(users)
        set_current_screen(callback.from_user.id, "violations")
        try:
            await callback.message.edit_text(
                _format_violations_text(snapshot),
                reply_markup=home_only_kb(),
            )
        except TelegramBadRequest:
            pass
        await callback.answer()
        return

    if action == "details":
        snapshot = tacho_snapshot(user["tacho_state"])
        save_users(users)
        set_current_screen(callback.from_user.id, "details")
        try:
            await callback.message.edit_text(
                _format_details_text(snapshot),
                reply_markup=home_only_kb(),
            )
        except TelegramBadRequest:
            pass
        await callback.answer()
        return

    if action == "history":
        snapshot = tacho_snapshot(user["tacho_state"])
        save_users(users)
        set_current_screen(callback.from_user.id, "history")
        try:
            await callback.message.edit_text(
                _format_history_text(snapshot),
                reply_markup=history_kb(),
            )
        except TelegramBadRequest:
            pass
        await callback.answer()
        return

    if action == "refresh":
        snapshot = tacho_snapshot(user["tacho_state"])
        status_duration = _status_duration_seconds(user["tacho_state"])
        save_users(users)
        try:
            await callback.message.edit_text(
                _format_main_text(snapshot, status_duration),
                reply_markup=main_kb(snapshot["status"]),
            )
        except TelegramBadRequest:
            pass
        await callback.answer("Обновлено")
        return

    # Повторное нажатие на уже активный статус не должно сбрасывать
    # "в этом статусе" в 0 — иначе водитель увидит обнуление времени.
    if action != user["tacho_state"].get("current_status"):
        switch_tacho_status(user["tacho_state"], action)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    status_duration = _status_duration_seconds(user["tacho_state"])
    try:
        await callback.message.edit_text(
            _format_main_text(snapshot, status_duration),
            reply_markup=main_kb(snapshot["status"]),
        )
    except TelegramBadRequest:
        pass
    await callback.answer()


@router.callback_query(F.data == "nav:home")
async def on_nav_home(callback: CallbackQuery) -> None:
    """Вернуться на главный экран "🚦 Сейчас"."""
    users = load_users()
    user = get_user(users, callback.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    status_duration = _status_duration_seconds(user["tacho_state"])
    set_current_screen(callback.from_user.id, "main")
    try:
        await callback.message.edit_text(
            _format_main_text(snapshot, status_duration),
            reply_markup=main_kb(snapshot["status"]),
        )
    except TelegramBadRequest:
        pass
    await callback.answer()


@router.callback_query(F.data == "nav:back")
async def on_nav_back(callback: CallbackQuery) -> None:
    """Вернуться к списку тем разъяснений."""
    set_current_screen(callback.from_user.id, "explain")
    await callback.message.edit_text(
        _format_explanation_list_text(),
        reply_markup=explanation_topics_kb(),
    )
    await callback.answer()
