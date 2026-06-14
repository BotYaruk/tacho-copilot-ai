# 🚛 Tacho Copilot AI

Telegram-бот для соответствия требованиям тахографа и рабочего времени:
**Dual Compliance System** — 🇪🇺 EU 561/2006 + 🇩🇪 ArbZG.

Бот: [@Tacho_Copilot_Ai_bot](https://t.me/Tacho_Copilot_Ai_bot)

## Настройка .env

Скопировать шаблон и заполнить реальными значениями:

```bash
cp .env.example .env
```

Обязательно: `BOT_TOKEN` (токен Telegram-бота).
Опционально: `ADMIN_ID`, `AI_API_KEY`/`OPENAI_API_KEY` (для AI-анализа отзывов тестировщиков, см. `core/feedback_ai.py`).

## Установка зависимостей

```bash
python3 -m venv venv
source venv/bin/activate    # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Запуск бота

```bash
python main.py
```

При успешном запуске в логе появится:
```
Run polling for bot @Tacho_Copilot_Ai_bot id=... - 'Tacho_Copilot_Ai'
```

## Данные

Персистентные данные хранятся в `data/` (создаётся автоматически):
- `data/users.json` — состояние тахографа каждого пользователя
- `data/feedback.json` — отзывы тестировщиков и результаты AI-анализа

## ⚠️ Что нельзя публиковать

- `.env` (реальные токены и API-ключи)
- `data/` (персональные данные пользователей и отзывы)
- `*.log` (логи могут содержать user_id и технические детали)
