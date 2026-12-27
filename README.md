# Sappers Arena

Многопользовательский сапёр с кампанией на 200 уровней, тренировками, дуэлями, рейтингами, магазином косметики, друзьями, достижениями и административной панелью. Интерфейс поддерживает английский, украинский, русский, чешский и испанский.

## Структура

- `backend/server.py` — небольшой ASGI entrypoint: приложение, middleware, регистрация роутов и lifecycle.
- `backend/core/` — авторизация, сессии, подключение к БД, индексы, общие зависимости и конфигурация.
- `backend/models/` — общие Pydantic-модели запросов и ответов.
- `backend/routes/` — отдельные HTTP/WS-модули: accounts, social, progression, scores, games, admin, multiplayer и system.
- `backend/services/` — каталоги, экономика, правила прогресса, достижения и обработка подтверждённых наград.
- `backend/multiplayer/` — состояние досок, WebSocket-hub, лобби и координация онлайн-матчей.
- `backend/admin_cli.py` — безопасное создание или смена пароля главного администратора оператором, без HTTP-аварийного маршрута.
- `backend/game_authority.py` — проверка игровых действий и результатов на сервере.
- `backend/tests_offline/` — тесты с изолированной базой; не обращаются к production.
- `backend/tests/` — исторические интеграционные тесты, требующие отдельного тестового сервера.
- `frontend/src/components/` — игровые экраны, профиль, магазин, навигация и общие UI-компоненты.
- `frontend/src/lib/` — клиент API, игровая логика и настройки.
- `frontend/electron/` — необязательный настольный клиент.
- `render.yaml` — конфигурация развёртывания.

Подробности нового игрового протокола: [docs/API.md](docs/API.md).

## Локальный запуск

Требуются Python 3.11 или совместимый 3.12, Node.js/npm и **отдельная локальная или тестовая MongoDB**.

1. Скопируй `backend/.env.example` в `backend/.env` и укажи тестовый MongoDB URI и имя БД. Настоящие секреты не добавляй в Git.
2. Установи backend-зависимости в отдельное виртуальное окружение и запусти сервер:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r backend/requirements-test.txt
   .\.venv\Scripts\python.exe -m uvicorn server:app --app-dir backend --host 127.0.0.1 --port 8000
   ```

3. В другом терминале скопируй `frontend/.env.example` в `frontend/.env.local`.

   ```powershell
   cd frontend
   npm ci
   npm start
   ```

По умолчанию сервер читает `backend/.env` или переменные Render. Старый `server.env` используется только при явном выборе `SAPPERS_ENV_FILE=server.env`. Для публичного HTTPS оставь `COOKIE_SECURE=true`.

## Проверки

```powershell
.\.venv\Scripts\python.exe -m pytest
cd frontend
npm run build
```

Для быстрой демонстрации frontend без реальной БД можно запустить одноразовый mock-сервер:

```powershell
.\.venv\Scripts\python.exe backend/tests_offline/mock_server.py --port 8000 --frontend-port 3000
# Только для локального тестирования админ-панели:
.\.venv\Scripts\python.exe backend/tests_offline/mock_server.py --port 8000 --frontend-port 3000 --admin-preview
```

Флаг `--admin-preview` создаёт временного администратора только в мок-БД и выводит его случайный пароль один раз в локальную консоль. Обычная база не используется; данные исчезают при остановке.


Его данные существуют только в памяти и удаляются при остановке.

Обычный pytest запускает только изолированные тесты. Старые сетевые тесты не запускай на реальных аккаунтах: для них требуется отдельный локальный сервер, собственная тестовая БД и явно заданный адрес. Для ручного security-скрипта применяется `SAPPERS_TEST_API_URL`; для исторического integration suite — `REACT_APP_BACKEND_URL`. Они намеренно запрещают удалённые адреса.

## Администратор

Создание root-аккаунта в новой БД и ручная смена пароля доступны только из операторского CLI, после подтверждения имени целевой БД и двойного ввода пароля.

```powershell
.\.venv\Scripts\python.exe -m backend.admin_cli --db-name sappers_local
.\.venv\Scripts\python.exe -m backend.admin_cli --db-name sappers_local --rotate
```

Команда с `--rotate` завершает старые сессии. Используй её только для намеренно выбранной БД.

## Публикация

Сначала проверь новую версию в отдельной тестовой БД и сервисе. На Render храни `MONGO_URL`, `DB_NAME` и остальные секреты в Environment, а не в репозитории. Не публикуй старые аварийные пароли и не запускай тесты на production. Если старый пароль или строка подключения когда-либо использовались, замени их и заверши старые сессии до обновления.
