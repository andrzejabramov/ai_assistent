"""API для раздела «Настройки» (ДЗ №1 п.4).

GET  /api/settings — текущие значения (секреты маскированы)
POST /api/settings — сохранить новые (только EDITABLE_KEYS)

Секреты НИКОГДА не возвращаются в открытом виде.
В proxy-режиме поля, управляемые secrets-proxy, помечены флагом
'managed_by': 'proxy' — фронт может показать их read-only.
"""

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.services import settings_service

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsUpdate(BaseModel):
    """Тело POST /api/settings.

    Все поля опциональны. None = не трогать. "" = очистить.
    """

    todoist_api_token: Optional[str] = None
    mcp_url: Optional[str] = None
    mcp_token: Optional[str] = None
    polza_api_key: Optional[str] = None


@router.get("")
async def get_settings(db: AsyncSession = Depends(get_db)):
    """Текущие настройки (секреты маскированы)."""
    data = await settings_service.get_masked(db)
    # В proxy-режиме токены фактически управляются secrets-proxy —
    # сообщаем фронту, чтобы показать поля read-only.
    if settings.secrets_source == "proxy":
        data["managed_by"] = "proxy"
    else:
        data["managed_by"] = "env"
    return data


@router.post("")
async def update_settings(
    payload: SettingsUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Сохранить новые настройки. Возвращает результат + актуальное состояние."""
    values = payload.model_dump(exclude_none=True)
    result = await settings_service.update_many(db, values)
    # После сохранения вернуть актуальное (маскированное) состояние
    data = await settings_service.get_masked(db)
    data["managed_by"] = "proxy" if settings.secrets_source == "proxy" else "env"
    return {"result": result, "settings": data}
