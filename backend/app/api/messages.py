from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel
from app.core.database import get_db
from app.models.message import Message

router = APIRouter(prefix="/api/chats/{chat_id}/messages", tags=["messages"])


class MessageCreate(BaseModel):
    role: str
    content: str


class MessageResponse(BaseModel):
    id: int
    chat_id: int
    role: str
    content: str
    created_at: str


@router.get("/", response_model=list[MessageResponse])
async def get_messages(chat_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Message)
        .where(Message.chat_id == chat_id)
        .order_by(Message.created_at.asc())
    )
    messages = result.scalars().all()
    return [
        MessageResponse(
            id=m.id,
            chat_id=m.chat_id,
            role=m.role,
            content=m.content,
            created_at=m.created_at.isoformat(),
        )
        for m in messages
    ]


@router.post("/", response_model=MessageResponse)
async def create_message(
    chat_id: int, message: MessageCreate, db: AsyncSession = Depends(get_db)
):
    new_message = Message(chat_id=chat_id, role=message.role, content=message.content)
    db.add(new_message)
    await db.commit()
    await db.refresh(new_message)
    return MessageResponse(
        id=new_message.id,
        chat_id=new_message.chat_id,
        role=new_message.role,
        content=new_message.content,
        created_at=new_message.created_at.isoformat(),
    )
