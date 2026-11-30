# Backend — шпаргалка (ai_assistant)

Полный справочник по backend: архитектура, API-контракт, модели БД,
как добавлять код, как отлаживать. Обновлять при значимых изменениях.

Обновлено: 2026-11-30. Покрывает ДЗ №1 (Todoist-агент) полностью.

---

## 1. Быстрый старт

````bash
cd ~/Desktop/projects/ai_assistant
docker compose up -d                      # поднять всё
docker compose logs --tail 20 backend     # логи backend
curl http://127.0.0.1:8000/health         # health

# проверить, что proxy живой
curl http://127.0.0.1:8090/health

# пересобрать backend (если менял requirements.txt)
docker compose up -d --build backend

Три контейнера:

ai_assistant-backend-1 — FastAPI, порт 8000

ai_assistant-frontend-1 — Vite, порт 5173

secrets-proxy — proxy-сервис, порт 127.0.0.1:8090

Сеть: ai_stack (внешняя, создаётся вручную docker network create ai_stack).
Через неё backend видит secrets-proxy по имени хоста.

2. Архитектура

┌─ frontend (Vite/React) ─────────┐
│  localhost:5173                 │
└───────────────┬─────────────────┘
                │ HTTP
┌───────────────▼─────────────────┐
│  backend (FastAPI) :8000        │
│  app/api/*        ← эндпоинты   │
│  app/agents/*     ← AI-агент    │
│  app/tools/*      ← HTTP-функции│
│  app/models/*     ← SQLAlchemy  │
└───────────────┬─────────────────┘
                │ http (ai_stack)
┌───────────────▼─────────────────┐
│  secrets-proxy :8080            │
│  подставляет токены             │
└───┬─────────┬─────────┬─────────┘
    │         │         │
  Todoist   Polza     (MCP — не используется)

  Ключевая идея: backend не знает реальных токенов. Он шлёт запросы в
secrets-proxy, а тот подставляет Authorization: Bearer <real>. Токены
живут только в secrets-proxy/.env.

3. Режим секретов: proxy vs env
Настройка в backend/app/core/config.py, поле secrets_source.
Оба режима полностью готовы — переключение без правок кода.

proxy (dev, сейчас)	env (prod)
SECRETS_SOURCE	proxy	env
PROXY_URL	http://secrets-proxy:8080	—
PROXY_KEY	64 символа из secrets-proxy/.env	—
TODOIST_API_TOKEN	— (пусто)	реальный
POLZA_API_KEY	— (пусто)	реальный
MCP_TOKEN/MCP_URL	— (пусто)	— (пока не используется)
Токены в backend	нет	есть
Куда идёт трафик	backend → proxy → API	backend → API напрямую
Вычисляемые свойства в config.py:

settings.todoist_base_url → http://secrets-proxy:8080/proxy/todoist/api/v1 (proxy) или https://api.todoist.com/api/v1 (env)

settings.polza_base_url → http://secrets-proxy:8080/proxy/polza/api/v1 (proxy) или https://polza.ai/api/v1 (env)

settings.mcp_endpoint → http://secrets-proxy:8080/proxy/mcp/mcp (proxy) или MCP_URL (env)

Модель в agents/agent.py _build_model():

proxy: AsyncOpenAI(base_url=settings.polza_base_url, api_key="dummy", default_headers={"X-Proxy-Key": ...}) — ключ подставит proxy

env: AsyncOpenAI(base_url=settings.polza_base_url, api_key=settings.polza_api_key) — прямой доступ

Валидация при старте:

proxy → требует PROXY_URL + PROXY_KEY

env → требует TODOIST_API_TOKEN + POLZA_API_KEY. MCP не обязателен (не используется)

При неполной конфигурации — ValidationError, приложение не стартует (fail-fast)

⚠️ Важно: env-режим валидируется, но end-to-end не протестирован —
в dev .env нет реальных TODOIST_API_TOKEN/POLZA_API_KEY. При переключении
на прод — обязательно прогнать smoke-тест из §10.

4. API-контракт
Все эндпоинты под /api. Ниже — формат запроса/ответа.

GET /health
json
{"status": "ok", "db": "connected"}
GET /api/chats/
json
[
  {"id": 1, "title": "Тестовый чат", "created_at": "2026-11-26T12:55:19.722531"}
]
POST /api/chats/
Body: {"title": "Новый чат"} (опционально, дефолт «Новый чат»)
Response: {"id": 1, "title": "...", "created_at": "..."}

PATCH /api/chats/{chat_id}
Body: {"title": "Новое название"}
Response: как у POST. 404, если чата нет.

DELETE /api/chats/{chat_id}
Response: {"status": "deleted"}. 404, если чата нет.
⚠️ Каскадного удаления сообщений нет — в SQLite FK без ON DELETE CASCADE.

GET /api/chats/{chat_id}/messages/
json
[
  {"id": 1, "chat_id": 1, "role": "user", "content": "...", "created_at": "..."},
  {"id": 2, "chat_id": 1, "role": "assistant", "content": "...", "created_at": "..."}
]
role: "user" | "assistant" | "tool" (последнее пока не пишется).

POST /api/chats/{chat_id}/messages/
Body: {"role": "user", "content": "..."}
Response: как элемент из GET.

POST /api/chats/{chat_id}/agent ⭐ (основной для чата)
Body:

json
{"message": "Создай задачу: подготовить презентацию к пятнице, высокий приоритет"}
Response:

json
{
  "reply": "Готово! Создал задачу «Подготовить презентацию»...",
  "tool_calls": [
    {"kind": "ToolCallItem", "raw": "..."},
    {"kind": "ToolCallOutputItem", "raw": "..."}
  ]
}
Коды ответа:

200 — успех (даже если агент вернул ошибку в reply)

404 — чат не найден

422 — пустой message или длиннее 4000 символов

Транзакционность: user-сообщение и assistant-ответ сохраняются одной
транзакцией только при успехе. При ошибке агента — ничего не пишется.
Это защита от «фантомных» сообщений (Баг 1).

### `GET /api/settings`
Текущие настройки. Секреты **маскированы** (первые 4 + последние 4).
```json
{
    "secrets_source": "proxy",
    "proxy_url": "http://secrets-proxy:8080",
    "polza_api_key": "",
    "todoist_api_token": "",
    "mcp_token": "uii_***...Ihyw",
    "mcp_url": "https://ai-api.neural-university.ru/mcp",
    "managed_by": "proxy"
}

managed_by: "proxy" | "env". В proxy-режиме токены управляются
secrets-proxy, поля в UI — read-only. В env — редактируемые.

POST /api/settings
Сохранить настройки. Body — только изменённые поля (null = не трогать,
"" = очистить):

json
{"mcp_url": "https://example.com/mcp", "todoist_api_token": "..."}
Response: {"result": {"updated": [...], "ignored": [...]}, "settings": {...}}

Allowlist: через UI можно менять только todoist_api_token,
mcp_url, mcp_token, polza_api_key. secrets_source, proxy_url,
proxy_key, database_url, admin_password — не меняются через API.

Приоритет при старте: БД > env. Если значение есть в app_settings —
перезаписывает env. Сохранение через POST синхронизирует в settings
без перезапуска контейнера.

Таблица: app_settings (key-value, key PK, value text, updated_at).

### Вставка B — в §9, в раздел «Известные баги»

После строки:
DELETE /api/chats/{id} не удаляет сообщения — FK без ON DELETE CASCADE.
В SQLite каскад включается PRAGMA foreign_keys=ON — не сделано.

- **`call_id` у `ToolCallOutputItem` может быть `null`** — зависит от
  провайдера. В `tool_calls` ответа `/agent` result-элементы сопоставлять
  с call-элементами **по порядку в массиве** (result идёт сразу после
  своего call), а не по `call_id`.

POST /api/chats/{chat_id}/agent/ (со слешем)
Не использовать — отдаёт 307 Redirect. Правильный путь — без слеша.

5. Модели БД
SQLite: backend/data/database.db. Обе модели наследуют общий Base
из app/core/database.py (Баг 2 — закрыт, один declarative_base()).

Chat (chats)
Поле	Тип	Примечание
id	int, PK, autoincrement
title	str	default "Новый чат"
created_at	datetime(tz=UTC)
Message (messages)
Поле	Тип	Примечание
id	int, PK
chat_id	int, FK→chats.id
role	str	"user" / "assistant" / "tool"
content	text
created_at	datetime(tz=UTC)
tool_name	str, nullable	⚠️ пока не заполняется
tool_args	text, nullable	⚠️ пока не заполняется
tool_result	text, nullable	⚠️ пока не заполняется
Гэп: поля tool_name/tool_args/tool_result объявлены, но run_agent
их не пишет. Сейчас tool-calls не сохраняются в БД — только в tool_calls
ответа (для UI). Если нужно для истории — заполнять в run_agent, разбирая
result.new_items.

6. Инструменты агента
Два уровня — низкий (tools/todoist.py) и высокий (agents/tools.py).

app/tools/todoist.py — HTTP-функции
get_todoist_tasks() → list[dict]

create_todoist_task(content, description, priority, due_string) → dict

update_todoist_task(task_id, content, description, priority, due_string) → dict

complete_todoist_task(task_id) → dict

delete_todoist_task(task_id) → dict

Все используют _base_url() (→ settings.todoist_base_url) и _headers()
(→ X-Proxy-Key или Bearer) — единая точка для обоих режимов.
API: Todoist Unified v1 (/api/v1/tasks, /api/v1/tasks/{id}/close,
/api/v1/tasks/{id} DELETE). Парсинг ответа: payload.get("results", [])
(не массив, а объект с results/next_cursor).

app/agents/tools.py — обёртки @function_tool
get_tasks() — все активные

get_tasks_due_this_week() — со сроком в текущую неделю (пн–вс), фильтр в Python

create_task(content, description="", priority=1, due_string="")

update_task(task_id, content=None, description=None, priority=None, due_string=None)

complete_task(task_id)

delete_task(task_id)

Правила для docstring'ов: модель их читает и по ним решает, когда
вызывать. Описывай примеры, ограничения, «НЕ делай X».

Правила для сроков (в INSTRUCTIONS):

Только natural language: "Friday", "next Monday", "tomorrow"

НЕ ISO-дата (2026-12-14) — это делает парсер Todoist

В отчёте не называть конкретные календарные даты — только «на пятницу»

7. Как добавить новый tool
Пример: get_tasks_by_priority(priority)

app/tools/todoist.py — низкоуровневая функция:

python
async def get_tasks_by_priority(priority: int) -> list[dict]:
    tasks = await get_todoist_tasks()
    return [t for t in tasks if t["priority"] == priority]
app/agents/tools.py — обёртка @function_tool:

python
@function_tool
async def get_tasks_by_priority(priority: int) -> list[dict]:
    """Получить задачи с указанным приоритетом.

    Args:
        priority: 1 = без приоритета, 2 = низкий, 3 = средний, 4 = высокий.
    """
    return await todoist.get_tasks_by_priority(priority)
app/agents/agent.py — добавить в tools=[...] в get_agent().

INSTRUCTIONS — добавить пункт:

text
- get_tasks_by_priority — задачи с указанным приоритетом (1–4).
Перезапуск — WatchFiles подхватит автоматически.

Проверка: docker compose exec -T backend python -c "from app.agents.tools import get_tasks_by_priority; print(get_tasks_by_priority.name)"

8. Как добавить новый эндпоинт
Пример: GET /api/notifications

app/api/notifications.py — новый роутер:

python
from fastapi import APIRouter
router = APIRouter(prefix="/api/notifications", tags=["notifications"])

@router.get("")
async def get_notifications():
    return {"items": []}
app/main.py — подключить:

python
from app.api import agent, chats, messages, notifications
...
app.include_router(notifications.router)
Перезапуск — WatchFiles подхватит.

Важно: @router.get(""), а не @router.get("/") — иначе будет 307
на запросы без завершающего слеша (см. §4).

9. Известные ограничения и отложенное
Отложено осознанно
admin_password="3333" в config.py — wontfix до перехода на Postgres.
Учебная SQLite, prod будет отдельным сервисом.

Известные баги
tool_name/tool_args/tool_result не пишутся в messages.
Tool-calls видны только в response.tool_calls (в памяти, не в БД).
См. §5.

DELETE /api/chats/{id} не удаляет сообщения — FK без ON DELETE CASCADE.
В SQLite каскад включается PRAGMA foreign_keys=ON — не сделано.

Ограничения MVP
Нет стриминга — ответ приходит целиком после генерации.

Нет rate limiting — прокси/proxy могут быть заспамлены.

Нет health-check для secrets-proxy из backend — если proxy лежит,
падают только запросы к модели/Todoist, health backend остаётся ok.

История чата — 20 сообщений (HISTORY_LIMIT в agent.py). Для
длинных диалогов теряется контекст.

env-режим не протестирован end-to-end (см. §3) — только валидация.

Технические особенности
Content-Encoding в proxy — forward.py выкидывает заголовок,
потому что httpx уже распаковал тело. Иначе клиент падает на повторной
распаковке.

Authorization case-insensitive merge — в forward.py есть
merge_headers_case_insensitive, чтобы Bearer dummy не оставался рядом
с реальным Bearer <real>.

POLZA_API_KEY в secrets-proxy/config.py — обязательное поле
polza_api_key: str = "" в Settings. Если забыть — KeyError в
forward.py на первом же запросе к /proxy/polza/*.

10. Отладка — рецепты
Посмотреть последние сообщения чата
bash
docker compose exec -T -e PYTHONPATH=/app backend python /tmp/show_messages.py
Проверить список задач в Todoist (в обход агента)
bash
docker compose exec -T -e PYTHONPATH=/app backend python /tmp/check_todoist.py
Проверить настройки backend изнутри
bash
docker compose exec -T backend python -c "
from app.core.config import settings
print('secrets_source:', settings.secrets_source)
print('todoist_base_url:', settings.todoist_base_url)
print('polza_base_url:', settings.polza_base_url)
print('proxy_key length:', len(settings.proxy_key))
"
Проверить, что proxy видит токен
bash
cd ~/Desktop/projects/secrets-proxy
docker compose exec -T secrets-proxy sh -c 'echo POLZA_API_KEY=${POLZA_API_KEY:0:10}...'
docker compose exec -T secrets-proxy sh -c 'grep -n polza_api_key /app/app/config.py'
Пересборка после правки requirements.txt
bash
docker compose up -d --build backend
Важно: docker compose restart НЕ пересобирает образ. Код app/*.py
смонтирован как volume ./backend:/app — WatchFiles подхватывает правки
.py автоматически. Пересборка нужна только для requirements.txt,
Dockerfile, docker-compose.yml.

Для secrets-proxy — наоборот: код в образ, volume нет. Любая правка
.py требует docker compose up -d --build secrets-proxy.

Очистить сообщения, оставить чаты
bash
docker compose exec -T backend python -c "
import sqlite3
from app.core.config import settings
from sqlalchemy.engine import make_url
db = make_url(settings.database_url).database
con = sqlite3.connect(db)
con.execute('DELETE FROM messages'); con.commit()
print('messages:', con.execute('SELECT COUNT(*) FROM messages').fetchone()[0])
print('chats:', con.execute('SELECT COUNT(*) FROM chats').fetchone()[0])
"
Smoke-тест агента (5 сценариев ДЗ №1 п.6)
bash
# 1) создать
curl -sS -X POST http://127.0.0.1:8000/api/chats/1/agent -H "Content-Type: application/json" -d '{"message": "Создай задачу: подготовить презентацию к пятнице, высокий приоритет"}'
# 2) список на неделю
curl -sS -X POST http://127.0.0.1:8000/api/chats/1/agent -H "Content-Type: application/json" -d '{"message": "Какие задачи у меня на эту неделю?"}'
# 3) перенести
curl -sS -X POST http://127.0.0.1:8000/api/chats/1/agent -H "Content-Type: application/json" -d '{"message": "Перенеси подготовку презентации на понедельник, приоритет средний"}'
# 4) выполнить
curl -sS -X POST http://127.0.0.1:8000/api/chats/1/agent -H "Content-Type: application/json" -d '{"message": "Отметь подготовку презентации выполненной"}'
11. Карта файлов
text
ai_assistant/
├── docker-compose.yml          # backend, frontend, networks ai_stack
├── .env                        # секреты (dev — только PROXY_KEY)
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt        # openai-agents, openai, mcp, fastapi, ...
│   ├── data/database.db        # SQLite (в .gitignore)
│   └── app/
│       ├── main.py             # FastAPI, lifespan, роутеры
│       ├── core/
│       │   ├── config.py       # Settings, SECRETS_SOURCE, свойства
│       │   └── database.py     # engine, Base, get_db
│       ├── models/
│       │   ├── chat.py         # Chat(Base)
│       │   └── message.py      # Message(Base)
│       ├── api/
│       │   ├── chats.py        # CRUD чатов
│       │   ├── messages.py     # сообщения
│       │   └── agent.py        # POST /agent ← основной для чата
│       ├── agents/
│       │   ├── agent.py        # сборка Agent + run_agent
│       │   └── tools.py        # 6 @function_tool
│       └── tools/
│           └── todoist.py      # 5 HTTP-функций Todoist v1
└── frontend/                   # (см. следующий чат)
    └── src/
        ├── App.tsx
        ├── services/api.ts     # getChats, createChat, ... (API_BASE)
        └── components/         # пока пусто
text
secrets-proxy/                  # отдельный проект
├── docker-compose.yml
├── .env                        # PROXY_KEY, TODOIST_API_TOKEN, MCP_TOKEN, POLZA_API_KEY
├── upstreams.yaml              # todoist, mcp, polza (allowlist)
└── app/
    ├── config.py               # Settings + polza_api_key
    ├── upstreams.py            # загрузка YAML, CompiledUpstream
    ├── forward.py              # пересылка + merge_headers_case_insensitive
    └── main.py                 # /health, /proxy/{upstream}/{path}
12. Что дальше (после ДЗ №1)
ДЗ №2: документы + совещания + предлагаемые задачи. Нужно:

загрузка файлов (python-multipart уже есть)

парсинг аудио в текст (whisper? какой-то API?)

база знаний (векторный поиск или полнотекстовый)

новые вкладки во фронте

ДЗ №3: Telegram-бот + интеграция с группами.

Технический долг: см. §9.

Правило поддержки: при добавлении эндпоинта / tool / модели —
обновлять соответствующий раздел этого файла. Скилл без поддержки
устаревает за неделю.
SKILL_EOF
mv /tmp/backend.skill.md ~/Desktop/projects/ai_assistant/docs/skills/backend.skill.md
echo "Создан: docs/skills/backend.skill.md ($(wc -l < ~/Desktop/projects/ai_assistant/docs/skills/backend.skill.md) строк)"
ls -la ~/Desktop/projects/ai_assistant/docs/skills/

````
