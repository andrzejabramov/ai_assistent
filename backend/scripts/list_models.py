import asyncio
import os
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

MCP_URL = os.getenv("MCP_URL", "https://ai-api.neural-university.ru/mcp")
MCP_TOKEN = os.getenv("MCP_TOKEN", "")

async def check_models():
    headers = {"Authorization": f"Bearer {MCP_TOKEN}"}
    async with streamablehttp_client(MCP_URL, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("🔍 Запрашиваем список моделей через инструмент list_models...\n")
            
            result = await session.call_tool("list_models", arguments={})
            
            for content in result.content:
                if hasattr(content, 'text'):
                    print(content.text)

if __name__ == "__main__":
    asyncio.run(check_models())
