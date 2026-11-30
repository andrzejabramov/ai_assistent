"""Сервис настроек: хранение в БД, синхронизация с Settings, маскирование.

Три задачи:
1. load_into_settings() — при старте приложения загрузить значения из БД
   и перезаписать поля в глобальном settings (приоритет БД > env).
2. get_masked() — вернуть текущие значения с маскированием секретов
   (для GET /api/settings). Полные значения НИКОГДА не отдаются в API.
3. update_many() — сохранить новые значения в БД и перезаписать в settings
   (для POST /api/settings).
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.app_setting import AppSetting

# Какие ключи разрешено менять через API.
# secrets_source, proxy_url, proxy_key — не меняются через UI:
#   - secrets_source определяет режим, меняется только в .env
#   - proxy_url/proxy_key — внутренние, пользователь их не должен видеть
EDITABLE_KEYS = {
    "todoist_api_token",
    "mcp_url",
    "mcp_token",
    "polza_api_key",
}

# Ключи, значения которых маскируются в GET.
SECRET_KEYS = {
    "todoist_api_token",
    "mcp_token",
    "polza_api_key",
    "proxy_key",
}


def _mask(value: str) -> str:
    """Замаскировать секрет: первые 4 + последние 4 символа, остальное *.

    Если длина < 8 — всё звёздочками (нельзя показать половину,
    это уже утечка). Пустое значение — пустая строка.
    """
    if not value:
        return ""
    if len(value) < 8:
        return "*" * len(value)
    return f"{value[:4]}{'*' * (len(value) - 8)}{value[-4:]}"


async def load_into_settings(db: AsyncSession) -> None:
    """Загрузить настройки из БД в глобальный settings (приоритет БД > env).

    Вызывается в lifespan при старте. Перезаписывает ТОЛЬКО поля из
    EDITABLE_KEYS + возможно другие, которые есть в БД.
    """
    result = await db.execute(select(AppSetting))
    rows = result.scalars().all()
    for row in rows:
        if hasattr(settings, row.key):
            setattr(settings, row.key, row.value)


async def get_masked(db: AsyncSession) -> dict:
    """Вернуть текущие настройки с маскированными секретами.

    Источник — БД если есть, иначе env (через settings).
    Полные токены НИКОГДА не возвращаются.
    """
    result = await db.execute(select(AppSetting))
    db_values = {row.key: row.value for row in result.scalars().all()}

    # Собираем ответ по всем EDITABLE_KEYS + контекст (режим, proxy_url)
    out: dict = {
        "secrets_source": settings.secrets_source,
        "proxy_url": settings.proxy_url if settings.secrets_source == "proxy" else "",
    }

    for key in EDITABLE_KEYS:
        # Приоритет: БД > env (settings)
        raw = db_values.get(key) or getattr(settings, key, "")
        out[key] = _mask(raw) if key in SECRET_KEYS else raw

    return out


async def update_many(db: AsyncSession, values: dict) -> dict:
    """Сохранить новые значения (только из EDITABLE_KEYS).

    Возвращает {'updated': [...], 'ignored': [...]} для отладки.
    Пустая строка = очистить поле (в БД будет '').
    None = не трогать.
    """
    updated: list[str] = []
    ignored: list[str] = []

    for key, value in values.items():
        if key not in EDITABLE_KEYS:
            ignored.append(key)
            continue
        if value is None:
            continue

        # upsert
        result = await db.execute(select(AppSetting).where(AppSetting.key == key))
        row = result.scalar_one_or_none()
        if row:
            row.value = value
            row.updated_at = datetime.now(timezone.utc)
        else:
            db.add(AppSetting(key=key, value=value))

        # синхронизировать в глобальный settings
        if hasattr(settings, key):
            setattr(settings, key, value)

        updated.append(key)

    await db.commit()
    return {"updated": updated, "ignored": ignored}
