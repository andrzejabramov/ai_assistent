"""Модель для хранения настроек приложения (key-value).

Используется для настроек, которые пользователь вводит через UI
(раздел «Настройки» по ДЗ №1 п.4): MCP URL/токен, Todoist API-токен.

Приоритет при старте: БД > env. Если в БД есть значение — оно
перезаписывает соответствующее поле в Settings. Если нет — остаётся env.
"""

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, String, Text

from app.core.database import Base


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String, primary_key=True)
    value = Column(Text, nullable=False, default="")
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
