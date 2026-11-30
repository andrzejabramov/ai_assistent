"""Сборка AI-агента и точка входа для API.

Модель: deepseek/deepseek-v4-flash-0731 через Polza (OpenAI-совместимый API).
Трафик: backend → secrets-proxy → polza.ai. В api.openai.com ничего не уходит.
Tracing отключён, чтобы SDK не слал телеметрию в OpenAI.
"""

from __future__ import annotations

import logging
import json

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
        client = AsyncOpenAI(
            base_url=settings.polza_base_url,
            api_key="dummy",
            default_headers={"X-Proxy-Key": settings.proxy_key},
        )
    else:
        client = AsyncOpenAI(
            base_url=settings.polza_base_url,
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

ПРАВИЛА РАБОТЫ СО СРОКАМИ (важно!):
7. В due_string передавай ТОЛЬКО natural language, ровно как назвал
   пользователь, но на английском:
   «пятница» → "Friday", «понедельник» → "Monday", «завтра» → "tomorrow",
   «следующий понедельник» → "next Monday", «через неделю» → "in 1 week".
8. НИКОГДА не вычисляй календарные даты сам и НЕ передавай ISO-формат
   (2026-12-14). Это работа Todoist natural language парсера — он знает
   правила лучше тебя. Твоя задача — передать фразу как есть.
9. В отчёте пользователю НЕ называй конкретную календарную дату
   («14 декабря»), если не получил её из ответа tool. Говори
   «на понедельник», «на пятницу», «на завтра» — без дат.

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


def _safe_json(value):
    """Распарсить JSON-строку, если возможно. Иначе вернуть как есть."""
    if value is None:
        return None
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return value


def _extract_tool_calls(new_items) -> list[dict]:
    """Извлечь tool-calls из result.new_items в структурированном виде.

    В openai-agents 0.2.x:
    - ToolCallItem: raw_item.function.name / raw_item.function.arguments
    - ToolCallOutputItem: output — прямой атрибут item (Any),
      call_id — на raw_item (может называться tool_call_id).
    """
    out: list[dict] = []
    for item in new_items:
        kind = type(item).__name__
        raw = getattr(item, "raw_item", None)

        if kind == "ToolCallItem" and raw is not None:
            fn = getattr(raw, "function", None)
            name = getattr(raw, "name", None) or getattr(fn, "name", None)
            args_raw = getattr(raw, "arguments", None) or getattr(fn, "arguments", None)
            out.append(
                {
                    "type": "call",
                    "call_id": getattr(raw, "call_id", None)
                    or getattr(raw, "id", None),
                    "name": name,
                    "arguments": _safe_json(args_raw),
                }
            )
        elif kind == "ToolCallOutputItem":
            # call_id: ищем везде, где может быть
            call_id = None
            if raw is not None:
                call_id = getattr(raw, "call_id", None) or getattr(
                    raw, "tool_call_id", None
                )
            if call_id is None:
                call_id = getattr(item, "call_id", None)

            # output — ПРЯМО на item (не на raw)
            output = getattr(item, "output", None)
            if isinstance(output, str):
                output = _safe_json(output)

            out.append(
                {
                    "type": "result",
                    "call_id": call_id,
                    "output": output,
                }
            )
    return out


async def run_agent(
    chat_id: int,
    user_message: str,
    db: AsyncSession,
) -> dict:
    """Обработать сообщение пользователя через агента.

    Транзакционная модель:
    1. Загрузить историю БЕЗ нового сообщения.
    2. Добавить новое сообщение в память.
    3. Вызвать агента.
    4. При успехе — сохранить user + assistant ОДНОЙ транзакцией.
    5. При ошибке — НЕ сохранять ничего (пользователь повторит).

    Это защищает от «фантомных» user-сообщений от упавших прогонов,
    которые иначе накапливаются и сбивают агента.
    """
    # 1) история БЕЗ нового сообщения
    history = await _load_history(chat_id, db)
    history.append({"role": "user", "content": user_message})

    # 2) вызов агента
    try:
        result: RunResult = await Runner.run(get_agent(), input=history)
    except Exception as e:
        logger.exception("Ошибка вызова агента (chat_id=%s)", chat_id)
        # НЕ сохраняем ничего — пользователь может повторить запрос.
        return {"reply": f"Ошибка при вызове агента: {e}", "tool_calls": []}

    reply = result.final_output or ""

    # 3) tool calls для отладки/UI
    # 3) tool calls — структурированно для UI
    tool_calls = _extract_tool_calls(result.new_items)

    # 4) сохраняем ТОЛЬКО при успехе — одной транзакцией
    user_msg = Message(chat_id=chat_id, role="user", content=user_message)
    assistant_msg = Message(chat_id=chat_id, role="assistant", content=reply)
    db.add(user_msg)
    db.add(assistant_msg)
    await db.commit()

    return {"reply": reply, "tool_calls": tool_calls}
