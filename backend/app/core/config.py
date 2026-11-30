from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    admin_login: str = "admin"
    admin_password: str = "3333"
    usd_to_rub_rate: float = 80.0

    # Источник внешних секретов (MCP_TOKEN, TODOIST_API_TOKEN):
    # - "proxy" (dev): токены в secrets-proxy, backend ходит через него
    # - "env"   (prod): токены приходят из .env, backend ходит напрямую
    secrets_source: Literal["proxy", "env"] = "proxy"

    # --- настройки proxy-режима ---
    proxy_url: str = "http://secrets-proxy:8080"
    proxy_key: str = ""

    # --- MCP (пока не используется, оставлено для будущего ДЗ №2) ---
    mcp_url: str = ""
    mcp_token: str = ""

    # --- настройки env-режима (пустые при secrets_source="proxy") ---
    todoist_api_token: str = ""
    polza_api_key: str = ""

    class Config:
        env_file = ".env"

    @model_validator(mode="after")
    def _validate_secrets(self) -> "Settings":
        if self.secrets_source == "proxy":
            if not self.proxy_url:
                raise ValueError("SECRETS_SOURCE=proxy требует PROXY_URL")
            if not self.proxy_key:
                raise ValueError("SECRETS_SOURCE=proxy требует PROXY_KEY")
        elif self.secrets_source == "env":
            if not self.todoist_api_token:
                raise ValueError("SECRETS_SOURCE=env требует TODOIST_API_TOKEN")
            if not self.polza_api_key:
                raise ValueError("SECRETS_SOURCE=env требует POLZA_API_KEY")
            if not self.mcp_token:
                raise ValueError("SECRETS_SOURCE=env требует MCP_TOKEN")
            if not self.mcp_url:
                raise ValueError("SECRETS_SOURCE=env требует MCP_URL")
        return self

    @property
    def todoist_base_url(self) -> str:
        """Базовый URL Todoist API (без завершающего /).

        Используется в tools/todoist.py: f"{base}/tasks" и т.д.
        """
        if self.secrets_source == "env":
            return "https://api.todoist.com/api/v1"
        return f"{self.proxy_url.rstrip('/')}/proxy/todoist/api/v1"

    @property
    def polza_base_url(self) -> str:
        """Базовый URL Polza (OpenAI-совместимый endpoint)."""
        if self.secrets_source == "env":
            return "https://polza.ai/api/v1"
        return f"{self.proxy_url.rstrip('/')}/proxy/polza/api/v1"

    @property
    def mcp_endpoint(self) -> str:
        """Полный URL MCP-сервера (с путём /mcp)."""
        if self.secrets_source == "env":
            return self.mcp_url
        return f"{self.proxy_url.rstrip('/')}/proxy/mcp/mcp"


settings = Settings()
