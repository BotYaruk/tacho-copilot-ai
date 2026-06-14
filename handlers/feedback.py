"""Сбор обратной связи от тестировщиков Tacho Copilot AI (v1.0.1).

Кнопка "🎤 Отзыв" -> запрос текста/голосового сообщения -> сырой отзыв
сохраняется в core.feedback_storage (отдельно от users.json/tacho_state)
-> попытка служебного AI-анализа (core.feedback_ai).

Водителю показывается ТОЛЬКО подтверждение "✅ Отзыв №<id> принят. Спасибо."
— результат AI-анализа никогда не показывается пользователю.

Если AI_API_KEY не задан — запись остаётся с ai_status="pending".
Если AI вернул ошибку — ai_status="failed". Слишком короткие отзывы и
повторы (дубликаты предыдущего отзыва того же пользователя) получают
ai_status="skipped" — это экономит вызовы AI. Во всех случаях сырой отзыв
(текст / file_id / транскрипт) уже сохранён до попытки AI-анализа.

Команды /feedback_stats и /feedback_export доступны только ADMIN_ID
(см. config.ADMIN_ID) и не показываются в обычном меню.
"""

import logging

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import FSInputFile, Message

from config import ADMIN_ID, APP_VERSION
from core.feedback_ai import analyze_feedback_async, is_ai_configured, transcribe_voice_async
from core.screen_state import get_current_screen
from core.feedback_storage import (
    FEEDBACK_FILE,
    add_feedback,
    build_today_report,
    compute_stats,
    get_last_feedback_text,
    load_feedback,
    update_feedback_ai,
)

logger = logging.getLogger(__name__)

router = Router()


class FeedbackStates(StatesGroup):
    waiting = State()


FEEDBACK_PROMPT = "\n".join([
    "🎤 Отзыв",
    "",
    "Запишите голосовое сообщение или отправьте текст.",
    "",
    "Можно сказать:",
    "• что не работает;",
    "• что непонятно;",
    "• где бот ошибся;",
    "• чего не хватает;",
    "• что понравилось.",
])

# Отзывы короче этого числа символов не отправляются в AI (экономия запросов).
MIN_FEEDBACK_LENGTH = 5


def _is_admin(message: Message) -> bool:
    return bool(ADMIN_ID) and str(message.from_user.id) == str(ADMIN_ID)


async def _run_ai_analysis(entry_id: int, user_id: int, text: str | None) -> None:
    """Best-effort AI-анализ текста отзыва (не влияет на ответ водителю).

    Пропускает анализ (ai_status="skipped") для слишком коротких отзывов и
    для отзывов, текстуально совпадающих с предыдущим отзывом того же
    пользователя. Если AI не настроен — оставляет ai_status="pending".
    При ошибке AI — помечает запись ai_status="failed".
    """
    if not text:
        return

    if len(text.strip()) < MIN_FEEDBACK_LENGTH:
        update_feedback_ai(entry_id, "skipped", {"skipped_reason": "too_short"})
        return

    if get_last_feedback_text(user_id, exclude_id=entry_id) == text:
        update_feedback_ai(entry_id, "skipped", {"skipped_reason": "duplicate"})
        return

    if not is_ai_configured():
        return

    try:
        result = await analyze_feedback_async(text)
    except Exception:
        logger.exception("feedback AI analysis failed for entry_id=%s", entry_id)
        update_feedback_ai(entry_id, "failed")
        return

    update_feedback_ai(entry_id, "done", result)


@router.message(F.text == "🎤 Отзыв")
async def on_feedback_text(message: Message, state: FSMContext) -> None:
    """Текстовая кнопка главного меню "🎤 Отзыв" — запрос отзыва.

    Запоминает текущий экран пользователя (core.screen_state) в FSM-данных,
    чтобы при сохранении отзыва передать его в add_feedback() как "screen".
    """
    screen = get_current_screen(message.from_user.id)
    await state.set_state(FeedbackStates.waiting)
    await state.update_data(screen=screen)
    await message.answer(FEEDBACK_PROMPT)


@router.message(StateFilter(FeedbackStates.waiting), F.voice)
async def on_feedback_voice(message: Message, state: FSMContext) -> None:
    """Голосовой отзыв: сохранить file_id, по возможности расшифровать, AI-анализ."""
    data = await state.get_data()
    screen = data.get("screen", "unknown")
    file_id = message.voice.file_id
    transcript = None

    if is_ai_configured():
        try:
            file = await message.bot.get_file(file_id)
            buffer = await message.bot.download_file(file.file_path)
            transcript = await transcribe_voice_async(buffer.read())
        except Exception:
            logger.exception("feedback voice transcription failed for file_id=%s", file_id)
            transcript = None

    entry = add_feedback(
        message.from_user.id,
        "voice",
        file_id=file_id,
        transcript=transcript,
        username=message.from_user.username,
        language=message.from_user.language_code,
        screen=screen,
        app_version=APP_VERSION,
    )
    await state.clear()
    await message.answer(f"✅ Отзыв №{entry['id']} принят. Спасибо.")

    await _run_ai_analysis(entry["id"], message.from_user.id, transcript)


@router.message(StateFilter(FeedbackStates.waiting), F.text)
async def on_feedback_message(message: Message, state: FSMContext) -> None:
    """Текстовый отзыв: сохранить текст, AI-анализ."""
    data = await state.get_data()
    screen = data.get("screen", "unknown")
    entry = add_feedback(
        message.from_user.id,
        "text",
        text=message.text,
        username=message.from_user.username,
        language=message.from_user.language_code,
        screen=screen,
        app_version=APP_VERSION,
    )
    await state.clear()
    await message.answer(f"✅ Отзыв №{entry['id']} принят. Спасибо.")

    await _run_ai_analysis(entry["id"], message.from_user.id, message.text)


@router.message(Command("feedback_stats"))
async def on_feedback_stats(message: Message) -> None:
    """Сводная статистика по отзывам (только ADMIN_ID)."""
    if not _is_admin(message):
        return

    stats = compute_stats()

    def _format_counts(title: str, counts: dict) -> str:
        if not counts:
            return f"{title}: —"
        items = ", ".join(f"{key}: {value}" for key, value in sorted(counts.items()))
        return f"{title}: {items}"

    lines = [
        "📊 Статистика отзывов",
        "",
        f"Всего: {stats['total']}",
        _format_counts("По типу", stats["by_kind"]),
        _format_counts("По статусу AI", stats["by_ai_status"]),
        _format_counts("По категории", stats["by_category"]),
        _format_counts("По приоритету", stats["by_priority"]),
        _format_counts("По версии", stats["by_target_version"]),
    ]
    await message.answer("\n".join(lines))


@router.message(Command("feedback_report_today"))
async def on_feedback_report_today(message: Message) -> None:
    """Markdown-отчёт по отзывам за последние 24 часа (только ADMIN_ID)."""
    if not _is_admin(message):
        return

    report = build_today_report(load_feedback())
    await message.answer(report)


@router.message(Command("feedback_export"))
async def on_feedback_export(message: Message) -> None:
    """Выгрузка data/feedback.json целиком (только ADMIN_ID)."""
    if not _is_admin(message):
        return

    if not load_feedback():
        await message.answer("Отзывов пока нет.")
        return

    await message.answer_document(FSInputFile(FEEDBACK_FILE, filename="feedback.json"))
