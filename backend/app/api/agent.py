"""Эндпоинт для общения с AI-агентом.

POST /api/chats/{chat_id}/agent
Body: {"message": "Создай задачу ..."}
Response: {"reply": "...", "tool_calls": [...]}
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.agent import run_agent
from app.core.database import get_db
from app.models.chat import Chat

router = APIRouter(prefix="/api/chats/{chat_id}/agent", tags=["agent"])


class AgentRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


class AgentResponse(BaseModel):
    reply: str
    tool_calls: list[dict]


@router.post("", response_model=AgentResponse)
async def chat_with_agent(
    chat_id: int,
    request: AgentRequest,
    db: AsyncSession = Depends(get_db),
):
    """Отправить сообщение агенту и получить ответ.

    Сохраняет user-сообщение, вызывает агента (модель + tools),
    сохраняет ответ ассистента. Все изменения в Todoist происходят
    через tools агента — реально, а не «понарошку».
    """
    result = await db.execute(select(Chat).where(Chat.id == chat_id))
    chat = result.scalar_one_or_none()
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    outcome = await run_agent(chat_id=chat_id, user_message=request.message, db=db)
    return AgentResponse(reply=outcome["reply"], tool_calls=outcome["tool_calls"])
