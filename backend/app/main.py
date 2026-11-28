from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.api import agent, chats, messages
from app.core.database import Base, engine

# ВАЖНО: импорт моделей нужен, чтобы они зарегистрировались в Base.metadata
from app.models import chat as _chat  # noqa: F401
from app.models import message as _message  # noqa: F401


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(title="AI Assistant Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chats.router)
app.include_router(messages.router)
app.include_router(agent.router)


@app.get("/health")
async def health_check():
    return {"status": "ok", "db": "connected"}
