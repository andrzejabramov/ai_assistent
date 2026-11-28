"""
Инструменты для работы с Todoist API (Unified API v1).

Режим доступа задаётся через settings.secrets_source:
- "proxy": base URL = settings.todoist_base_url, заголовок X-Proxy-Key
- "env":   base URL = https://api.todoist.com/api/v1, Bearer <token>
"""

import httpx
from typing import List, Optional
from pydantic import BaseModel

from app.core.config import settings


def _base_url() -> str:
    return settings.todoist_base_url.rstrip("/")


def _headers() -> dict[str, str]:
    if settings.secrets_source == "proxy":
        return {"X-Proxy-Key": settings.proxy_key}
    return {"Authorization": f"Bearer {settings.todoist_api_token}"}


class TodoistTask(BaseModel):
    id: str
    content: str
    description: str
    priority: int
    due_string: Optional[str] = None


async def get_todoist_tasks() -> List[dict]:
    """Получить список активных задач из Todoist (Unified API v1)."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(
            f"{_base_url()}/tasks",
            headers=_headers(),
        )
        response.raise_for_status()
        payload = response.json()
        tasks = payload.get("results", [])
        return [
            {
                "id": t["id"],
                "content": t["content"],
                "description": t.get("description", ""),
                "priority": t.get("priority", 1),
                "due": t.get("due") or {},
            }
            for t in tasks
        ]


async def create_todoist_task(
    content: str, description: str = "", priority: int = 1, due_string: str = ""
) -> dict:
    """Создать новую задачу (Unified API v1).

    priority: 1 (нет), 2 (низкий), 3 (средний), 4 (высокий)
    """
    payload: dict = {
        "content": content,
        "description": description,
        "priority": priority,
    }
    if due_string:
        payload["due_string"] = due_string

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{_base_url()}/tasks",
            headers=_headers(),
            json=payload,
        )
        response.raise_for_status()
        task = response.json()
        return {
            "status": "success",
            "task_id": task["id"],
            "content": task["content"],
        }


async def update_todoist_task(
    task_id: str,
    content: Optional[str] = None,
    description: Optional[str] = None,
    priority: Optional[int] = None,
    due_string: Optional[str] = None,
) -> dict:
    """Обновить задачу (Unified API v1).

    Частичное обновление: передаются только те поля, которые нужно изменить.
    Если параметр = None — поле не включается в payload и остаётся прежним.
    """
    payload: dict = {}
    if content is not None:
        payload["content"] = content
    if description is not None:
        payload["description"] = description
    if priority is not None:
        payload["priority"] = priority
    if due_string is not None:
        payload["due_string"] = due_string

    if not payload:
        return {
            "status": "error",
            "detail": "Не передано ни одного поля для обновления",
        }

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{_base_url()}/tasks/{task_id}",
            headers=_headers(),
            json=payload,
        )
        response.raise_for_status()
        task = response.json()
        return {
            "status": "success",
            "task_id": task["id"],
            "content": task["content"],
            "priority": task.get("priority", 1),
            "due": task.get("due") or {},
        }


async def complete_todoist_task(task_id: str) -> dict:
    """Отметить задачу выполненной (Unified API v1: POST /tasks/{id}/close)."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{_base_url()}/tasks/{task_id}/close",
            headers=_headers(),
        )
        response.raise_for_status()
        return {"status": "success", "task_id": task_id, "action": "completed"}


async def delete_todoist_task(task_id: str) -> dict:
    """Удалить задачу навсегда (Unified API v1: DELETE /tasks/{id} → 204)."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.delete(
            f"{_base_url()}/tasks/{task_id}",
            headers=_headers(),
        )
        response.raise_for_status()
        return {"status": "success", "task_id": task_id, "action": "deleted"}
