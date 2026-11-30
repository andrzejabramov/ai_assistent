"""Tools для агента: обёртки над tools/todoist.py.

Каждая функция декорирована @function_tool — OpenAI Agents SDK
автоматически генерирует JSON-схему из type hints и docstring.
Docstring важен: модель читает его, чтобы понять, когда вызывать tool.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from agents import function_tool

from app.tools import todoist

# ---------- чтение ----------


@function_tool
async def get_tasks() -> list[dict]:
    """Получить все активные задачи пользователя из Todoist.

    Возвращает список задач. Каждая задача содержит:
    id, content (название), description (описание),
    priority (1=нет, 2=низкий, 3=средний, 4=высокий),
    due (объект с полем date, если срок задан).
    """
    return await todoist.get_todoist_tasks()


@function_tool
async def get_tasks_due_this_week() -> list[dict]:
    """Получить задачи, у которых срок попадает в текущую неделю (пн–вс).

    Используй этот tool, когда пользователь спрашивает
    «какие задачи на эту неделю / на неделе / до конца недели».
    Задачи без срока в результат не попадают.
    """
    tasks = await todoist.get_todoist_tasks()

    now = datetime.now(timezone.utc).date()
    # Понедельник текущей недели
    monday = now - timedelta(days=now.weekday())
    sunday = monday + timedelta(days=6)

    result: list[dict] = []
    for t in tasks:
        due = t.get("due") or {}
        date_str = due.get("date")
        if not date_str:
            continue
        try:
            due_date = datetime.fromisoformat(date_str).date()
        except ValueError:
            continue
        if monday <= due_date <= sunday:
            result.append(t)
    return result


# ---------- запись ----------


@function_tool
async def create_task(
    content: str,
    description: str = "",
    priority: int = 1,
    due_string: str = "",
) -> dict:
    """Создать новую задачу в Todoist.

    Args:
        content: Название задачи, короткое и понятное.
        description: Описание (детали, контекст). Опционально.
        priority: 1 = без приоритета, 2 = низкий, 3 = средний, 4 = высокий.
        due_string: Срок в естественном языке Todoist:
            "tomorrow", "Friday", "next Monday", "in 1 week".
            НЕ передавай ISO-дату (2026-12-14) — модель не должна
            вычислять календарные даты, это работа парсера Todoist.
            Если пользователь не назвал срок — оставь пустым, НЕ придумывай.

    Возвращает {'status': 'success', 'task_id': ..., 'content': ...}.
    """
    return await todoist.create_todoist_task(
        content=content,
        description=description,
        priority=priority,
        due_string=due_string,
    )


@function_tool
async def update_task(
    task_id: str,
    content: Optional[str] = None,
    description: Optional[str] = None,
    priority: Optional[int] = None,
    due_string: Optional[str] = None,
) -> dict:
    """Обновить существующую задачу. Передавай ТОЛЬКО те поля, которые
    пользователь явно попросил изменить. Остальные оставь None.

    Args:
        task_id: ID задачи (получи из get_tasks, если не знаешь).
        content: Новое название.
        description: Новое описание.
        priority: Новый приоритет (1–4).
        due_string: Новый срок в естественном языке Todoist
            ("Friday", "next Monday", "tomorrow"). НЕ передавай
            ISO-дату (2026-12-14) — модель не должна вычислять
            календарные даты, это работа парсера Todoist.

    Возвращает обновлённую задачу.
    """
    return await todoist.update_todoist_task(
        task_id=task_id,
        content=content,
        description=description,
        priority=priority,
        due_string=due_string,
    )


@function_tool
async def complete_task(task_id: str) -> dict:
    """Отметить задачу выполненной (закрыть её в Todoist).

    Args:
        task_id: ID задачи (получи из get_tasks, если не знаешь).

    Возвращает {'status': 'success', 'action': 'completed'}.
    """
    return await todoist.complete_todoist_task(task_id=task_id)


@function_tool
async def delete_task(task_id: str) -> dict:
    """Удалить задачу навсегда.

    Args:
        task_id: ID задачи (получи из get_tasks, если не знаешь).

    Возвращает {'status': 'success', 'action': 'deleted'}.
    """
    return await todoist.delete_todoist_task(task_id=task_id)
