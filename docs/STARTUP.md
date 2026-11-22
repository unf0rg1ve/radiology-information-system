# Запуск Make-nAppointment на Windows

## Повторный запуск на этом компьютере

1. Откройте Docker Desktop и дождитесь запуска Docker Engine.
2. Откройте PowerShell и выполните:

```powershell
cd "C:\Users\Work\Documents\MyProjects\Radiology IS"
docker compose up -d
```

3. Откройте [приложение](http://localhost:3000). Документация API доступна на [http://localhost:8000/docs](http://localhost:8000/docs).

Команда запускает PostgreSQL, backend, frontend с Nginx, Ollama и Orthanc PACS. Backend сам применяет миграции Alembic и загружает начальные справочники. Загрузка локальной модели Ollama запускается в фоне; при первом старте ей требуется интернет и дополнительное время.

Orthanc хранит новые DICOM-исследования в Docker volume `orthanc_data`. Для модальностей опубликован DICOM-порт `4243` (AE Title `ORTHANC`); HTTP-порт Orthanc доступен только внутри Docker-сети. Уже существующая база отдельного Windows Orthanc автоматически не переносится и не изменяется — для переноса старых исследований нужна отдельная миграция.

При новой установке создаётся пользователь `admin` с паролем `admin123`. Если пароль уже изменён, используйте свой: повторный запуск его не сбрасывает.

## Как проверить запуск

```powershell
docker compose ps
Invoke-RestMethod http://localhost:8000/health
(Invoke-WebRequest http://localhost:3000).StatusCode
```

Ожидаемый результат: пять контейнеров в состоянии `Up`, базы данных и Orthanc — `healthy`/`running`, backend возвращает `status: ok`, frontend — код `200`. Сразу после запуска backend может ещё выполнять миграции; если запрос не прошёл, повторите его через несколько секунд.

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

Orthanc, DICOMweb, Python webhook и Stone Web Viewer запускаются вместе с приложением в Compose. Для подключения модальностей используйте AE Title `ORTHANC`, адрес Docker-хоста и порт `4243`. Веб-порт Orthanc не публикуется на хост; просмотр идёт через интерфейс RIS.

## Если не запускается

- **Ошибка подключения к Docker Engine:** откройте Docker Desktop и дождитесь его готовности. Если доступ к Docker запрещён, проверьте, что терминал запущен под тем же пользователем, которому доступен Docker Desktop.
- **Backend остановился или frontend показывает 502:** выполните `docker compose logs --tail=100 backend`, затем после устранения причины — `docker compose up -d backend`. Если 502 остаётся при работающем backend, выполните `docker compose restart frontend`.
- **Порт занят:** проверьте порты `3000`, `4243`, `8000`, `5432`, `11434` через `Get-NetTCPConnection -State Listen`; закройте только известную вам программу, занимающую нужный порт, или измените `ORTHANC_DICOM_PORT` в `.env`.
- **После правок frontend видна старая версия:** выполните `docker compose up -d --build frontend` и обновите страницу браузера.
- **Не удаётся расшифровать ключ провайдера:** проверьте, что используется исходный `.env.ai`, и пересоздайте backend командой выше.

Основной способ запуска в этой инструкции — команды PowerShell. `start-server.bat` требует локальный Python для определения LAN-адреса, обновляет `.env` и запускает все Docker-сервисы; Python-зависимость `aiohttp` и отдельный Orthanc не нужны.
