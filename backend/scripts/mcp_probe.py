"""
Спайк школьного MCP: проверяем, что реально отдает сервер.
Запуск: docker compose exec backend python scripts/mcp_probe.py
"""

import asyncio
import os
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

MCP_URL = os.getenv("MCP_URL", "https://ai-api.neural-university.ru/mcp")
MCP_TOKEN = os.getenv("MCP_TOKEN", "")


async def probe():
    if not MCP_TOKEN:
        print("❌ MCP_TOKEN не задан. Добавь его в .env и перезапусти контейнер.")
        return

    print(f"🔍 Подключаемся к {MCP_URL}...")

    headers = {"Authorization": f"Bearer {MCP_TOKEN}"}

    async with streamablehttp_client(MCP_URL, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("✅ Подключение установлено\n")

            # 1. Проверяем инструменты
            print("=" * 50)
            print("📦 TOOLS (инструменты)")
            print("=" * 50)
            tools = await session.list_tools()
            if tools.tools:
                for tool in tools.tools:
                    print(f"  • {tool.name}: {tool.description}")
            else:
                print("  (пусто — инструментов нет)")
            print()

            # 2. Проверяем ресурсы
            print("=" * 50)
            print("📚 RESOURCES (ресурсы)")
            print("=" * 50)
            resources = await session.list_resources()
            if resources.resources:
                for res in resources.resources:
                    print(f"  • {res.uri}: {res.name}")
            else:
                print("  (пусто — ресурсов нет)")
            print()

            # 3. Проверяем промпты
            print("=" * 50)
            print("💬 PROMPTS (шаблоны промптов)")
            print("=" * 50)
            prompts = await session.list_prompts()
            if prompts.prompts:
                for prompt in prompts.prompts:
                    print(f"  • {prompt.name}: {prompt.description}")
            else:
                print("  (пусто — промптов нет)")
            print()

            print("=" * 50)
            print("✅ Спайк завершен")
            print("=" * 50)


if __name__ == "__main__":
    asyncio.run(probe())
