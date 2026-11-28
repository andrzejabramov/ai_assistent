"""Сборка AI-агента и точка входа для API.

Модель: deepseek/deepseek-v4-flash-0731 через Polza (OpenAI-совместимый API).
Трафик: backend → secrets-proxy → polza.ai. В api.openai.com ничего не уходит.
Tracing отключён, чтобы SDK не слал телеметрию в OpenAI.
"""

from __future__ import annotations

import logging

from agents import (
    Agent,
    OpenAIChatCompletionsModel,
    Runner,
    RunResult,
    set_tracing_disabled,
)
from agents.models.openai_provider import OpenAIProvider
from openai import AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.tools import (
    complete_task,
    create_task,
    delete_task,
    get_tasks,
    get_tasks_due_this_week,
    update_task,
)
from app.core.config import settings
from app.models.message import Message

logger = logging.getLogger("ai_assistant.agent")

# Отключаем телеметрию OpenAI раз и навсегда для этого процесса.
set_tracing_disabled(True)

# ---------- модель ----------


def _build_model() -> OpenAIChatCompletionsModel:
    """Собрать модель DeepSeek через Polza.

    В proxy-режиме api_key фиктивный — реальный токен подставляет
    secrets-proxy. В env-режиме используем прямой ключ Polza из .env.
    """
    if settings.secrets_source == "proxy":
        base_url = f"{settings.proxy_url.rstrip('/')}/proxy/polza/api/v1"
        client = AsyncOpenAI(
            base_url=base_url,
            api_key="dummy",  # реальный ключ подставит secrets-proxy
            default_headers={"X-Proxy-Key": settings.proxy_key},
        )
    else:
        client = AsyncOpenAI(
            base_url="https://polza.ai/api/v1",
            api_key=settings.polza_api_key,
        )
    return OpenAIChatCompletionsModel(
        model="deepseek/deepseek-v4-flash-0731",
        openai_client=client,
    )


# ---------- инструкции агента ----------

INSTRUCTIONS = """Ты — AI-ассистент для управления задачами в Todoist.
Отвечай на русском языке, кратко и по делу.

Твои возможности (реализованы как tools):
- get_tasks — получить все активные задачи.
- get_tasks_due_this_week — задачи со сроком на текущей неделе (пн–вс).
- create_task — создать задачу (название, описание, приоритет, срок).
- update_task — изменить название/описание/приоритет/срок у задачи по её ID.
- complete_task — отметить задачу выполненной.
- delete_task — удалить задачу навсегда.

Правила:
1. Приоритеты: 1 = без приоритета, 2 = низкий, 3 = средний, 4 = высокий.
2. Если пользователь не назвал срок — НЕ придумывай его, оставь пустым.
3. Если нужно изменить/выполнить/удалить задачу, а ты не знаешь её ID —
   сначала вызови get_tasks и найди задачу по названию.
4. Если пользователь спрашивает «задачи на эту неделю» — используй
   get_tasks_due_this_week, не фильтруй get_tasks вручную.
5. После каждого изменения (создал/обновил/выполнил/удалил) —
   коротко отчитайся пользователю: что именно сделано.
6. Не выдумывай задачи и ID — работай только с реальными данными из tools.

Примеры:
- «Создай задачу: подготовить презентацию к пятнице, высокий приоритет»
  → create_task(content="Подготовить презентацию", priority=4, due_string="Friday")
- «Какие задачи у меня на эту неделю?»
  → get_tasks_due_this_week(), затем перечисли их с датами.
- «Перенеси подготовку презентации на понедельник, приоритет средний»
  → get_tasks() → find by content → update_task(id, due_string="next Monday", priority=3)
"""


# ---------- сборка агента (ленивый синглтон) ----------

_agent: Agent | None = None


def get_agent() -> Agent:
    global _agent
    if _agent is None:
        _agent = Agent(
            name="Todoist Assistant",
            instructions=INSTRUCTIONS,
            model=_build_model(),
            tools=[
                get_tasks,
                get_tasks_due_this_week,
                create_task,
                update_task,
                complete_task,
                delete_task,
            ],
        )
    return _agent


# ---------- загрузка истории ----------

HISTORY_LIMIT = 20


async def _load_history(chat_id: int, db: AsyncSession) -> list[dict]:
    """Последние N сообщений чата в формате, который понимает Runner.run."""
    stmt = (
        select(Message)
        .where(Message.chat_id == chat_id)
        .where(Message.role.in_(["user", "assistant"]))
        .order_by(Message.created_at.desc())
        .limit(HISTORY_LIMIT)
    )
    result = await db.execute(stmt)
    rows = list(result.scalars().all())
    rows.reverse()  # в хронологическом порядке
    return [{"role": m.role, "content": m.content} for m in rows]


# ---------- основной вызов ----------


async def run_agent(
    chat_id: int,
    user_message: str,
    db: AsyncSession,
) -> dict:
    """Обработать сообщение пользователя через агента.

    Шаги:
    1. Сохранить user-сообщение.
    2. Загрузить историю чата (последние 20 реплик).
    3. Вызвать Runner.run с историей + новым сообщением.
    4. Сохранить финальный ответ агента.
    5. Вернуть {reply, tool_calls}.

    Args:
        chat_id: ID чата.
        user_message: текст от пользователя.
        db: async-сессия SQLAlchemy.

    Returns:
        {'reply': str, 'tool_calls': list[dict]}
    """
    # 1) сохранить user
    user_msg = Message(chat_id=chat_id, role="user", content=user_message)
    db.add(user_msg)
    await db.commit()

    # 2) история (включая только что сохранённое user-сообщение)
    history = await _load_history(chat_id, db)

    # 3) вызов агента
    try:
        result: RunResult = await Runner.run(get_agent(), input=history)
    except Exception as e:
        logger.exception("Ошибка вызова агента")
        return {"reply": f"Ошибка при вызове агента: {e}", "tool_calls": []}

    reply = result.final_output or ""

    # 4) собрать tool calls для отладки/UI
    tool_calls: list[dict] = []
    for item in result.new_items:
        kind = type(item).__name__
        if kind in ("ToolCallItem", "ToolCallOutputItem"):
            tool_calls.append({"kind": kind, "raw": str(item)})

    # 5) сохранить ответ ассистента
    assistant_msg = Message(chat_id=chat_id, role="assistant", content=reply)
    db.add(assistant_msg)
    await db.commit()

    return {"reply": reply, "tool_calls": tool_calls}
