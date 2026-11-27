"""
Инструменты для работы с Todoist API (Unified API v1)
"""

import httpx
from typing import List, Optional
from pydantic import BaseModel

from app.core.config import settings

TODOIST_API_URL = "https://api.todoist.com/rest/v2"


class TodoistTask(BaseModel):
    id: str
    content: str
    description: str
    priority: int
    due_string: Optional[str] = None


async def get_todoist_tasks() -> List[dict]:
    """Получить список активных задач из Todoist."""
    if not settings.todoist_api_token:
        return [{"error": "TODOIST_API_TOKEN не настроен"}]

    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{TODOIST_API_URL}/tasks",
            headers={"Authorization": f"Bearer {settings.todoist_api_token}"},
        )
        response.raise_for_status()
        tasks = response.json()
        return [
            {
                "id": t["id"],
                "content": t["content"],
                "priority": t["priority"],
                "due": t.get("due", {}),
            }
            for t in tasks
        ]


async def create_todoist_task(
    content: str, description: str = "", priority: int = 1, due_string: str = ""
) -> dict:
    """
    Создать новую задачу в Todoist.
    priority: 1 (нет), 2 (низкий), 3 (средний), 4 (высокий)
    """
    if not settings.todoist_api_token:
        return {"error": "TODOIST_API_TOKEN не настроен"}

    payload = {
        "content": content,
        "description": description,
        "priority": priority,
    }
    if due_string:
        payload["due_string"] = due_string

    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{TODOIST_API_URL}/tasks",
            headers={"Authorization": f"Bearer {settings.todoist_api_token}"},
            json=payload,
        )
        response.raise_for_status()
        task = response.json()
        return {"status": "success", "task_id": task["id"], "content": task["content"]}
