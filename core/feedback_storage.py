"""Хранилище отзывов тестировщиков Tacho Copilot AI (v1.0.1).

Отдельный файл data/feedback.json — НЕ связан с data/users.json и
tacho_state. Хранит сырой отзыв (текст или voice file_id + транскрипт),
контекст (username, language, screen, app_version) и результат служебного
AI-анализа (core/feedback_ai.py).

Записи, созданные до появления полей username/language/screen/app_version,
не содержат их — все функции этого модуля читают такие записи через
entry.get(...) с дефолтами и не ломаются на старых данных.

ai_status:
- "pending" — AI не настроен или анализ ещё не выполнялся
- "done"    — анализ выполнен, ai_result заполнен
- "failed"  — AI вернул ошибку, сырой отзыв всё равно сохранён
- "skipped" — анализ пропущен (слишком короткий текст или дубликат
              предыдущего отзыва того же пользователя), ai_result
              содержит {"skipped_reason": ...}

Только чистая работа с JSON-файлом — без Telegram/aiogram, без AI-вызовов.
"""

import json
import os
import time

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
FEEDBACK_FILE = os.path.join(DATA_DIR, "feedback.json")


def load_feedback() -> list:
    """Загрузить список отзывов из data/feedback.json.

    Если файл отсутствует, пустой или повреждён — вернуть пустой список.
    """
    if not os.path.exists(FEEDBACK_FILE):
        return []

    try:
        with open(FEEDBACK_FILE, "r", encoding="utf-8") as f:
            content = f.read()
        if not content.strip():
            return []
        entries = json.loads(content)
    except (OSError, json.JSONDecodeError):
        return []

    return entries if isinstance(entries, list) else []


def save_feedback(entries: list) -> None:
    """Сохранить список отзывов в data/feedback.json (atomic write)."""
    os.makedirs(DATA_DIR, exist_ok=True)

    tmp_path = FEEDBACK_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)

    os.replace(tmp_path, FEEDBACK_FILE)


def add_feedback(
    user_id: int | str,
    kind: str,
    text: str | None = None,
    file_id: str | None = None,
    transcript: str | None = None,
    username: str | None = None,
    language: str | None = None,
    screen: str = "unknown",
    app_version: str | None = None,
) -> dict:
    """Добавить сырую запись отзыва и вернуть её (с присвоенным "id").

    kind: "text" | "voice". ai_status по умолчанию "pending".
    username/language — из message.from_user, screen — экран, с которого
    пользователь ушёл в отзыв ("unknown", если неизвестен).
    """
    entries = load_feedback()
    entry = {
        "id": len(entries) + 1,
        "user_id": str(user_id),
        "username": username,
        "language": language,
        "screen": screen,
        "app_version": app_version,
        "kind": kind,
        "text": text,
        "file_id": file_id,
        "transcript": transcript,
        "created_at": time.time(),
        "ai_status": "pending",
        "ai_result": None,
    }
    entries.append(entry)
    save_feedback(entries)
    return entry


def update_feedback_ai(entry_id: int, ai_status: str, ai_result: dict | None = None) -> None:
    """Обновить результат AI-анализа записи по "id" ("done" | "failed" | "skipped")."""
    entries = load_feedback()
    for entry in entries:
        if entry.get("id") == entry_id:
            entry["ai_status"] = ai_status
            entry["ai_result"] = ai_result
            break
    save_feedback(entries)


def get_last_feedback_text(user_id: int | str, exclude_id: int) -> str | None:
    """Вернуть текст (или транскрипт) предыдущего отзыва того же пользователя.

    Используется для дедупликации: если новый отзыв текстуально совпадает
    с предыдущим отзывом этого же пользователя, AI-анализ не повторяется.
    Возвращает None, если предыдущих отзывов с текстом нет.
    """
    entries = load_feedback()
    for entry in reversed(entries):
        if entry.get("id") == exclude_id:
            continue
        if str(entry.get("user_id")) != str(user_id):
            continue
        text = entry.get("text") or entry.get("transcript")
        if text:
            return text
    return None


PRIORITY_ORDER = ["critical", "high", "medium", "low"]
PRIORITY_LABELS = {
    "critical": "🔴 critical",
    "high": "🟠 high",
    "medium": "🟡 medium",
    "low": "⚪ low",
}


def build_today_report(entries: list | None = None, since_ts: float | None = None) -> str:
    """Сформировать markdown-отчёт по отзывам за последние 24 часа.

    Группирует записи с готовым ai_result (ai_status="done") по priority
    (critical/high/medium/low), затем добавляет блок "Повторяющиеся
    проблемы" для записей с совпадающим short_summary. Записи без
    ai_result (pending/failed/skipped) и старые записи без новых полей
    обрабатываются через .get(...) с дефолтами "unknown"/"—".
    """
    if entries is None:
        entries = load_feedback()
    if since_ts is None:
        since_ts = time.time() - 24 * 3600

    recent = [e for e in entries if e.get("created_at", 0) >= since_ts]
    analyzed = [e for e in recent if e.get("ai_status") == "done" and e.get("ai_result")]

    lines = [f"## Отчёт по отзывам — за последние 24 часа", ""]
    lines.append(f"Всего отзывов за период: {len(recent)} (с готовым анализом: {len(analyzed)})")
    lines.append("")

    by_priority: dict[str, list] = {p: [] for p in PRIORITY_ORDER}
    for entry in analyzed:
        priority = entry["ai_result"].get("priority", "low")
        by_priority.setdefault(priority, []).append(entry)

    for priority in PRIORITY_ORDER:
        items = by_priority.get(priority) or []
        if not items:
            continue
        lines.append(f"### {PRIORITY_LABELS.get(priority, priority)}")
        for entry in items:
            result = entry["ai_result"]
            lines.append(
                f"- [#{entry['id']}] {result.get('category', 'other')} "
                f"| screen={entry.get('screen', 'unknown')} "
                f"| v{entry.get('app_version', '—')}"
            )
            lines.append(f"  {result.get('short_summary', '—')}")
            lines.append(f"  → Рекомендация: {result.get('recommended_action', '—')}")
        lines.append("")

    # Повторяющиеся проблемы: совпадающий short_summary у разных записей.
    summaries: dict[str, list] = {}
    for entry in analyzed:
        summary = (entry["ai_result"].get("short_summary") or "").strip().lower()
        if summary:
            summaries.setdefault(summary, []).append(entry["id"])

    repeated = {summary: ids for summary, ids in summaries.items() if len(ids) >= 2}
    if repeated:
        lines.append("### Повторяющиеся проблемы")
        for summary, ids in repeated.items():
            ids_str = ", ".join(f"#{i}" for i in ids)
            lines.append(f"- {summary} — встречается в {ids_str} ({len(ids)} отзыва(ов))")
        lines.append("")

    if not analyzed:
        lines.append("_Нет отзывов с готовым AI-анализом за этот период._")

    return "\n".join(lines)


def compute_stats(entries: list | None = None) -> dict:
    """Посчитать сводную статистику по отзывам для /feedback_stats."""
    if entries is None:
        entries = load_feedback()

    stats = {
        "total": len(entries),
        "by_kind": {},
        "by_ai_status": {},
        "by_category": {},
        "by_priority": {},
        "by_target_version": {},
    }

    for entry in entries:
        kind = entry.get("kind", "unknown")
        stats["by_kind"][kind] = stats["by_kind"].get(kind, 0) + 1

        ai_status = entry.get("ai_status", "unknown")
        stats["by_ai_status"][ai_status] = stats["by_ai_status"].get(ai_status, 0) + 1

        ai_result = entry.get("ai_result") or {}
        category = ai_result.get("category")
        if category:
            stats["by_category"][category] = stats["by_category"].get(category, 0) + 1

        priority = ai_result.get("priority")
        if priority:
            stats["by_priority"][priority] = stats["by_priority"].get(priority, 0) + 1

        target_version = ai_result.get("target_version")
        if target_version:
            stats["by_target_version"][target_version] = (
                stats["by_target_version"].get(target_version, 0) + 1
            )

    return stats
