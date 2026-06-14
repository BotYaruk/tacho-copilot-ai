"""Простое JSON-хранилище пользователей Tacho Copilot AI.

Хранит для каждого Telegram-пользователя:
- tacho_state — состояние тахографа (core.tacho_core.new_tacho_state())
- settings    — минимальные настройки пользователя
- created_at, updated_at — unix-таймстампы (UTC)

Файл данных: data/users.json (относительно корня проекта).

Только хранение данных в JSON-файле — без Telegram/aiogram, без подписок,
без оплаты, без AI.
"""

import json
import os
import time

from core.tacho_core import new_tacho_state, normalize_tacho_state

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
USERS_FILE = os.path.join(DATA_DIR, "users.json")

DEFAULT_SETTINGS = {
    "language": "ru",
    "alerts_enabled": True,
    "timezone": "Europe/Berlin",
}


def load_users() -> dict:
    """Загрузить всех пользователей из data/users.json.

    Если файл отсутствует, пустой или повреждён — вернуть пустой dict
    (повреждённый файл предварительно копируется в users.json.bak).
    Состояние tacho_state каждого пользователя нормализуется через
    normalize_tacho_state().
    """
    if not os.path.exists(USERS_FILE):
        return {}

    try:
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            content = f.read()
        if not content.strip():
            return {}
        users = json.loads(content)
    except (OSError, json.JSONDecodeError):
        try:
            if os.path.exists(USERS_FILE):
                bak_path = USERS_FILE + ".bak"
                with open(USERS_FILE, "rb") as src, open(bak_path, "wb") as dst:
                    dst.write(src.read())
        except OSError:
            pass
        return {}

    if not isinstance(users, dict):
        return {}

    for user_data in users.values():
        if isinstance(user_data, dict) and "tacho_state" in user_data:
            normalize_tacho_state(user_data["tacho_state"])

    return users


def save_users(users: dict) -> None:
    """Сохранить всех пользователей в data/users.json.

    Безопасное сохранение: запись во временный файл, затем atomic replace.
    Создаёт папку data/, если она отсутствует.
    """
    os.makedirs(DATA_DIR, exist_ok=True)

    tmp_path = USERS_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)

    os.replace(tmp_path, USERS_FILE)


def get_user(users: dict, user_id: int | str) -> dict:
    """Получить запись пользователя, создав её при первом обращении.

    Новый пользователь получает:
    - tacho_state = new_tacho_state()
    - settings = DEFAULT_SETTINGS (копия)
    - created_at = updated_at = текущее время (unix timestamp)
    """
    key = str(user_id)
    if key not in users:
        now = time.time()
        users[key] = {
            "tacho_state": new_tacho_state(),
            "settings": dict(DEFAULT_SETTINGS),
            "created_at": now,
            "updated_at": now,
        }
    return users[key]


def update_user(users: dict, user_id: int | str, user_data: dict) -> None:
    """Обновить запись пользователя и проставить updated_at."""
    key = str(user_id)
    user_data["updated_at"] = time.time()
    users[key] = user_data
