# Баги, найденные DSH (2026-11-27)

## Критичные

- [ ] `main.py:29-30` — `chats.router` подключён дважды
- [ ] `models/chat.py` и `models/message.py` — два разных `declarative_base()`, нужна общая Base
- [ ] Отсутствуют `__init__.py` в `app/`, `api/`, `models/`, `services/`, `agents/`

## Средние

- [ ] `tools/todoist.py` — токен через `os.getenv` при импорте, а не через settings
- [ ] `tools/todoist.py` — docstring говорит «Unified API v1», URL указывает на `rest/v2`
- [ ] `config.py` — пароль админа по умолчанию захардкожен ("3333")
- [ ] `frontend/src/services/api.ts` — `API_BASE` захардкожен, нужна env-переменная

## Мелочи

- [ ] `Docker-compose.yml` — регистр имени файла (стандарт `docker-compose.yml`)
- [ ] Пустые папки: `agents/`, `services/`, `tests/`, `pages/`, `hooks/`, `styles/`, `types/`, `public/`, `components/*`
- [ ] Артефакты в репозитории: `__pycache__`, `.DS_Store`, `backend/data/database.db` — проверить `.gitignore`
- [x] `main.py:29-30` — `chats.router` подключён дважды
- [x] `Docker-compose.yml` → `docker-compose.yml` (переименован)
- [x] Отсутствуют `__init__.py` в `app/`, `api/`, `models/`, `services/`, `agents/`
- [x] `tools/todoist.py` — токен через `os.getenv` при импорте, а не через settings
