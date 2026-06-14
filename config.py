"""Конфигурация Tacho Copilot AI: чтение переменных окружения из .env.

Поддерживаемые переменные:
- BOT_TOKEN          — токен Telegram-бота (обязателен)
- ADMIN_ID           — Telegram ID администратора (опционально)
- ENVIRONMENT        — "development" | "production" (по умолчанию "development")
- DEFAULT_TIMEZONE   — таймзона по умолчанию (по умолчанию "Europe/Berlin")
- DATA_DIR           — папка для данных (по умолчанию "data")
- LOG_LEVEL          — уровень логирования (по умолчанию "INFO")
- AI_API_KEY         — ключ для AI-анализа отзывов (опционально, см. core/feedback_ai.py)
- AI_API_URL         — URL чат-эндпоинта AI (по умолчанию OpenAI-совместимый)
- AI_MODEL           — модель для анализа отзывов
- AI_TRANSCRIBE_URL  — URL эндпоинта расшифровки голосовых сообщений
- AI_TRANSCRIBE_MODEL — модель расшифровки голосовых сообщений

APP_VERSION — версия продукта, записывается в каждый отзыв (не из .env).

Без оплаты/подписок, без Redis/PostgreSQL. AI используется только для
служебного анализа отзывов тестировщиков (core/feedback_ai.py) и не
участвует в логике тахографа/EU561/ArbZG.
"""

import os

from dotenv import load_dotenv

load_dotenv(override=True)

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError(
        "BOT_TOKEN не задан. Создайте файл .env (см. .env.example) "
        "и укажите в нём BOT_TOKEN=<токен вашего Telegram-бота>."
    )

ADMIN_ID = os.getenv("ADMIN_ID")

ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
DEFAULT_TIMEZONE = os.getenv("DEFAULT_TIMEZONE", "Europe/Berlin")
DATA_DIR = os.getenv("DATA_DIR", "data")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Версия продукта, записывается в каждый отзыв (core/feedback_storage.py),
# чтобы видеть, на какой версии бота получен отзыв.
APP_VERSION = "1.0.1"

# AI-анализ отзывов тестировщиков (core/feedback_ai.py). Опционально:
# если AI_API_KEY не задан, отзывы сохраняются с ai_status="pending".
AI_API_KEY = os.getenv("AI_API_KEY") or os.getenv("OPENAI_API_KEY")
AI_API_URL = os.getenv("AI_API_URL", "https://api.openai.com/v1/chat/completions")
AI_MODEL = os.getenv("AI_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
AI_TRANSCRIBE_URL = os.getenv("AI_TRANSCRIBE_URL", "https://api.openai.com/v1/audio/transcriptions")
AI_TRANSCRIBE_MODEL = os.getenv("AI_TRANSCRIBE_MODEL", "whisper-1")
