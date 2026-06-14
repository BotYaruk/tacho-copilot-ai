"""Экран "⚠️ Нарушения и рекомендации" Tacho Copilot AI.

Использует:
- core.tacho_core (tacho_snapshot)
- core.tacho_recommendations (classify_break_violation, generate_recommendation)
- storage.users (load_users, save_users, get_user)
- keyboards.violations_kb (violations_kb)

Без AI/оплаты/подписок/GPS/WebApp/фото тахографа. Новые клавиатуры здесь
не создаются (кроме keyboards/violations_kb.py).
"""

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message

from core.screen_state import set_current_screen
from core.tacho_core import switch_tacho_status, tacho_snapshot
from core.tacho_recommendations import classify_break_violation, generate_recommendation
from keyboards.violations_kb import violations_kb
from storage.users import get_user, load_users, save_users

router = Router()

# Уровни нарушений, при которых показываются кнопки быстрых действий.
ACTION_LEVELS = {"yellow", "orange", "red", "critical"}


def _fmt_duration(seconds: float) -> str:
    """Например: 4500 -> '1ч 15м', 1800 -> '30м'."""
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m = rem // 60
    if h == 0:
        return f"{m}м"
    return f"{h}ч {m:02d}м"


# Единый эмодзи-уровень для ArbZG-заголовков (приводим к стилю EU 561,
# который уже содержит эмодзи в title из core.tacho_recommendations).
LEVEL_EMOJI = {
    "green": "🟢",
    "yellow": "🟡",
    "orange": "🟠",
    "red": "🔴",
    "critical": "🚨",
}


def _format_item_lines(title: str, reason: str, action: str) -> list[str]:
    """Компактный блок нарушения: заголовок + "Причина" + "Действие" (3 строки)."""
    return [title, f"Причина: {reason}", f"Действие: {action}"]


def _needs_action(eu_break: dict, arbzg_violations: list[dict]) -> bool:
    """True, если по EU 561 или ArbZG есть нарушение уровня yellow/orange/red/critical."""
    if eu_break["level"] in ACTION_LEVELS:
        return True
    return any(v.get("level") in ACTION_LEVELS for v in arbzg_violations)


def _format_violations_text(snapshot: dict) -> str:
    """Текст экрана "⚠️ Нарушения и рекомендации" (Dual Compliance: EU 561 + ArbZG)."""
    today = snapshot["today"]
    warning = snapshot["warning"]
    arbzg = snapshot.get("arbzg")
    arbzg_violations = snapshot.get("arbzg_violations", [])

    eu_break = classify_break_violation(
        warning["remaining_seconds"], today["continuous_driving_seconds"]
    )

    lines = [
        "⚠️ Нарушения и рекомендации",
        "",
        "🇪🇺 EU 561",
        *_format_item_lines(eu_break["title"], eu_break["reason"], eu_break["action"]),
        "",
        "🇩🇪 ArbZG",
    ]

    if arbzg_violations:
        for v in arbzg_violations:
            emoji = LEVEL_EMOJI.get(v["level"], "")
            title = f"{emoji} {v['title']}".strip()
            lines.extend(_format_item_lines(title, v["reason"], v["action"]))
    else:
        lines.append("ℹ️ Данные ArbZG недоступны")

    if arbzg:
        lines.append(f"Рабочее время: {_fmt_duration(arbzg['daily_work']['used_seconds'])}")

    recommendation = generate_recommendation(warning["remaining_seconds"], arbzg_violations)

    lines += [
        "",
        "🤖 Рекомендация",
        recommendation["title"],
    ]
    # "Можно ехать" дублирует время из заголовка EU 561, кроме случая
    # "🟢 Нарушений не обнаружено", где в EU-заголовке времени нет.
    if eu_break["level"] == "green":
        lines.append(f"Можно ехать: {recommendation['can_drive']}")
    lines.append(f"Рекомендуемая пауза: {recommendation['next_break']}")
    lines.append(f"Риск по ArbZG: {recommendation['arbzg_risk']}")

    return "\n".join(lines)


def _violations_show_actions(snapshot: dict) -> bool:
    """Показывать ли кнопки быстрых действий (☕/🛌) для данного snapshot."""
    today = snapshot["today"]
    warning = snapshot["warning"]
    arbzg_violations = snapshot.get("arbzg_violations", [])

    eu_break = classify_break_violation(
        warning["remaining_seconds"], today["continuous_driving_seconds"]
    )
    return _needs_action(eu_break, arbzg_violations)


@router.message(F.text == "⚠️ Нарушения")
async def on_violations_text(message: Message) -> None:
    """Текстовая кнопка главного меню "⚠️ Нарушения"."""
    users = load_users()
    user = get_user(users, message.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    set_current_screen(message.from_user.id, "violations")
    await message.answer(
        _format_violations_text(snapshot),
        reply_markup=violations_kb(_violations_show_actions(snapshot)),
    )


@router.callback_query(F.data == "violations:refresh")
async def on_violations_refresh(callback: CallbackQuery) -> None:
    """Кнопка "🔄 Обновить" на экране нарушений."""
    users = load_users()
    user = get_user(users, callback.from_user.id)
    save_users(users)

    snapshot = tacho_snapshot(user["tacho_state"])
    try:
        await callback.message.edit_text(
            _format_violations_text(snapshot),
            reply_markup=violations_kb(_violations_show_actions(snapshot)),
        )
    except TelegramBadRequest:
        pass
    await callback.answer("Обновлено")


# Соответствие callback_data -> (новый статус, текст подтверждения)
QUICK_ACTION_STATUS = {
    "violations:start_break": ("break", "☕ Сейчас: Пауза"),
    "violations:start_rest": ("rest", "🛌 Сейчас: Отдых"),
}


@router.callback_query(F.data.in_(QUICK_ACTION_STATUS.keys()))
async def on_violations_quick_action(callback: CallbackQuery) -> None:
    """Кнопки "☕ Начать паузу" / "🛌 Начать отдых" на экране нарушений."""
    new_status, status_line = QUICK_ACTION_STATUS[callback.data]

    users = load_users()
    user = get_user(users, callback.from_user.id)
    switch_tacho_status(user["tacho_state"], new_status)
    save_users(users)

    await callback.message.answer(f"✅ Статус изменён\n\n{status_line}")

    # Обновлённый главный экран "🚦 Сейчас" (импорт здесь — чтобы избежать
    # циклического импорта handlers.dashboard <-> handlers.violations при
    # загрузке модулей).
    from handlers.dashboard import _format_main_text, _status_duration_seconds
    from keyboards.dashboard_kb import main_kb

    snapshot = tacho_snapshot(user["tacho_state"])
    status_duration = _status_duration_seconds(user["tacho_state"])
    await callback.message.answer(
        _format_main_text(snapshot, status_duration),
        reply_markup=main_kb(snapshot["status"]),
    )

    # Обновляем экран нарушений: статус сменился, кнопки могут исчезнуть.
    try:
        await callback.message.edit_text(
            _format_violations_text(snapshot),
            reply_markup=violations_kb(_violations_show_actions(snapshot)),
        )
    except TelegramBadRequest:
        pass

    await callback.answer("Статус изменён")
