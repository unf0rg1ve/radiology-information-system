# Запуск Make-nAppointment на Windows

## Повторный запуск на этом компьютере

1. Откройте Docker Desktop и дождитесь запуска Docker Engine.
2. Откройте PowerShell и выполните:

```powershell
cd "C:\Users\Work\Documents\MyProjects\Radiology IS"
docker compose up -d
```

3. Откройте [приложение](http://localhost:3000). Документация API доступна на [http://localhost:8000/docs](http://localhost:8000/docs).

Команда запускает PostgreSQL, backend, frontend с Nginx и Ollama. Backend сам применяет миграции Alembic и загружает начальные справочники. Загрузка локальной модели Ollama запускается в фоне; при первом старте ей требуется интернет и дополнительное время.

При новой установке создаётся пользователь `admin` с паролем `admin123`. Если пароль уже изменён, используйте свой: повторный запуск его не сбрасывает.

## Как проверить запуск

```powershell
docker compose ps
Invoke-RestMethod http://localhost:8000/health
(Invoke-WebRequest http://localhost:3000).StatusCode
```

Ожидаемый результат: четыре контейнера в состоянии `Up`, база данных — `healthy`, backend возвращает `status: ok`, frontend — код `200`. Сразу после запуска backend может ещё выполнять миграции; если запрос не прошёл, повторите его через несколько секунд.

Логи и текущая миграция:

```powershell
docker compose logs --tail=100 backend
docker compose exec -T backend alembic current
```

## Остановка, повторный запуск и обновление

Все команды выполняйте из папки проекта.

```powershell
# Остановить проект; данные остаются в Docker-томах
docker compose stop

# Запустить снова
docker compose up -d

# Перезапустить backend без изменения настроек окружения
docker compose restart backend

# Пересобрать и запустить после изменения frontend, Dockerfile или зависимостей
docker compose up -d --build

# Применить изменённые .env/.env.ai к backend
docker compose up -d --force-recreate backend
```

Для обычной остановки используйте `stop`. Команда `docker compose down -v` удаляет тома с базой данных, архивом и моделями; она не нужна для перезапуска.

## Файлы настроек и ИИ

В текущей папке уже подготовлены `.env` и `.env.ai`. Для повторного запуска создавать их заново не нужно.

- `.env` содержит `HOST_IP`, используемый в ссылках DICOM и настройках CORS. При смене адреса компьютера в локальной сети обновите это значение. Для работы только на данном компьютере можно использовать `HOST_IP=localhost`.
- `.env.ai` содержит `AI_ENCRYPTION_KEY` — серверный ключ шифрования сохранённых API-ключей. Compose требует этот файл даже при работе без ИИ. Сохраните его при переносе проекта вместе с базой: новый ключ не сможет расшифровать старые записи.

В новой копии без существующей базы создайте `.env` с `HOST_IP=localhost` и `.env.ai` с `AI_ENCRYPTION_KEY=...`. Новый ключ можно получить установленным Python без дополнительных библиотек:

```powershell
python -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

Поместите полученное значение после `AI_ENCRYPTION_KEY=` в `.env.ai`. Для новой установки также потребуется первая сборка: `docker compose up -d --build`.

API-ключ модели вводится в приложении: **Администрирование → Настройки ИИ → выбрать подключение → API-ключ → Сохранить → Проверить соединение**. Серверный `AI_ENCRYPTION_KEY` и API-ключ Gemini/OpenAI — разные ключи. Запущенный контейнер Ollama сам по себе не переключает выбранного в приложении провайдера.

## Просмотр DICOM-снимков

В этой конфигурации Orthanc установлен отдельно на Windows и не входит в Docker Compose. Для снимков должны работать оба компонента:

1. Orthanc с нужными плагинами DICOMweb/Stone Web Viewer на `127.0.0.1:8042`. Запустите установленную службу Orthanc через «Службы» Windows.
2. Прокси проекта на порту `8043`. В отдельном PowerShell, из папки проекта:

```powershell
# Только если aiohttp ещё не установлен в выбранном Python
python -m pip install aiohttp

python .\orthanc-proxy.py
```

Оставьте окно прокси открытым; `Ctrl+C` остановит его. Проверить порты можно командами:

```powershell
Test-NetConnection 127.0.0.1 -Port 8042
Test-NetConnection 127.0.0.1 -Port 8043
```

Пациенты, направления и остальные функции RIS запускаются без Orthanc; для загрузки и просмотра снимков нужны Orthanc и прокси. Если Orthanc не установлен, сначала потребуется его отдельная настройка.

## Если не запускается

- **Ошибка подключения к Docker Engine:** откройте Docker Desktop и дождитесь его готовности. Если доступ к Docker запрещён, проверьте, что терминал запущен под тем же пользователем, которому доступен Docker Desktop.
- **Backend остановился или frontend показывает 502:** выполните `docker compose logs --tail=100 backend`, затем после устранения причины — `docker compose up -d backend`. Если 502 остаётся при работающем backend, выполните `docker compose restart frontend`.
- **Порт занят:** проверьте порты `3000`, `8000`, `5432`, `11434` через `Get-NetTCPConnection -State Listen`; закройте только известную вам программу, занимающую нужный порт, или измените публикацию порта в Compose.
- **После правок frontend видна старая версия:** выполните `docker compose up -d --build frontend` и обновите страницу браузера.
- **Не удаётся расшифровать ключ провайдера:** проверьте, что используется исходный `.env.ai`, и пересоздайте backend командой выше.

Основной способ запуска в этой инструкции — команды PowerShell. Имеющийся `start-server.bat` требует локального Python и aiohttp, обновляет LAN-адрес и перезапускает прокси на порту 8043. Он не запускает службу Orthanc и не открывает браузер автоматически.
