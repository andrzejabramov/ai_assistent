from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import agent, chats, messages, settings as settings_api
from app.core.database import AsyncSessionLocal, Base, engine
from app.services.settings_service import load_into_settings

# ВАЖНО: импорт моделей нужен, чтобы они зарегистрировались в Base.metadata
from app.models import app_setting as _app_setting  # noqa: F401
from app.models import chat as _chat  # noqa: F401
from app.models import message as _message  # noqa: F401


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1) создать таблицы (включая app_settings)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # 2) загрузить настройки из БД в settings (приоритет БД > env)
    async with AsyncSessionLocal() as db:
        await load_into_settings(db)

    yield


app = FastAPI(title="AI Assistant Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chats.router)
app.include_router(messages.router)
app.include_router(agent.router)
app.include_router(settings_api.router)


@app.get("/health")
async def health_check():
    return {"status": "ok", "db": "connected"}
