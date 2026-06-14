"""Служебный AI-анализ отзывов тестировщиков Tacho Copilot AI (v1.0.1).

ВАЖНО: результат этого модуля НИКОГДА не показывается водителю — он
используется только для внутренней категоризации отзывов (см.
core/feedback_storage.py и handlers/feedback.py). Водитель видит только
подтверждение "✅ Отзыв принят. Спасибо.".

Не участвует в логике тахографа / EU561 / ArbZG.

API-ключ читается из .env через config.AI_API_KEY — никогда не хранится
в коде. Если AI_API_KEY не задан, функции этого модуля не вызываются
(см. is_ai_configured()).

Любая сетевая/форматная ошибка должна быть обработана вызывающим кодом:
функции этого модуля могут поднимать исключения — сырой отзыв к этому
моменту уже сохранён в storage.
"""

import asyncio
import json

import requests

from config import AI_API_KEY, AI_API_URL, AI_MODEL, AI_TRANSCRIBE_MODEL, AI_TRANSCRIBE_URL

CATEGORIES = [
    "bug",
    "calculation_error",
    "ux_problem",
    "unclear_text",
    "missing_feature",
    "false_expectation",
    "positive_feedback",
    "other",
]
PRIORITIES = ["critical", "high", "medium", "low"]
TARGET_VERSIONS = ["v1.0.1", "v1.1", "v2.0", "ignore"]

ANALYSIS_SYSTEM_PROMPT = (
    "Ты помогаешь разобрать отзыв водителя-тестировщика Telegram-бота "
    "Tacho Copilot AI (тахограф, EU 561/2006, ArbZG). "
    "Верни ТОЛЬКО JSON-объект с полями:\n"
    f"- category: один из {CATEGORIES}\n"
    "  (calculation_error — водитель считает, что бот неверно посчитал "
    "время вождения/отдыха/рабочего времени или вынес неверный вердикт "
    "по EU 561/2006 или ArbZG; bug — прочие технические сбои)\n"
    f"- priority: один из {PRIORITIES}\n"
    "- short_summary: короткое описание сути отзыва на русском (1 предложение)\n"
    "- recommended_action: что сделать разработчику, на русском (1 предложение)\n"
    f"- target_version: один из {TARGET_VERSIONS}"
)


def is_ai_configured() -> bool:
    """True, если задан AI_API_KEY (.env) и AI-анализ можно выполнять."""
    return bool(AI_API_KEY)


def analyze_feedback(text: str) -> dict:
    """Запросить у AI структурированный результат по тексту отзыва.

    Возвращает {category, priority, short_summary, recommended_action,
    target_version}. Поднимает исключение при ошибке сети/формата —
    вызывающий код переводит запись в ai_status="failed".
    """
    response = requests.post(
        AI_API_URL,
        headers={
            "Authorization": f"Bearer {AI_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": AI_MODEL,
            "messages": [
                {"role": "system", "content": ANALYSIS_SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
            "response_format": {"type": "json_object"},
        },
        timeout=30,
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    result = json.loads(content)

    if result.get("category") not in CATEGORIES:
        result["category"] = "other"
    if result.get("priority") not in PRIORITIES:
        result["priority"] = "medium"
    if result.get("target_version") not in TARGET_VERSIONS:
        result["target_version"] = "v1.1"
    result.setdefault("short_summary", "")
    result.setdefault("recommended_action", "")

    return result


def transcribe_voice(audio_bytes: bytes, filename: str = "voice.ogg") -> str:
    """Расшифровать голосовое сообщение в текст.

    Поднимает исключение при ошибке сети/формата — вызывающий код
    оставляет transcript=None и продолжает (сырой отзыв уже сохранён).
    """
    response = requests.post(
        AI_TRANSCRIBE_URL,
        headers={"Authorization": f"Bearer {AI_API_KEY}"},
        files={"file": (filename, audio_bytes, "audio/ogg")},
        data={"model": AI_TRANSCRIBE_MODEL},
        timeout=60,
    )
    response.raise_for_status()
    return response.json()["text"]


async def analyze_feedback_async(text: str) -> dict:
    """Асинхронная обёртка над analyze_feedback (не блокирует event loop)."""
    return await asyncio.to_thread(analyze_feedback, text)


async def transcribe_voice_async(audio_bytes: bytes, filename: str = "voice.ogg") -> str:
    """Асинхронная обёртка над transcribe_voice (не блокирует event loop)."""
    return await asyncio.to_thread(transcribe_voice, audio_bytes, filename)
