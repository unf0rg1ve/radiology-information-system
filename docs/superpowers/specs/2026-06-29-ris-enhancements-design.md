# RIS MVP — Доработки: Hot/Cold Data, AI Assistant, GitHub интеграции

**Дата:** 2026-06-29
**Версия:** 1.0

---

## 1. Hot/Cold Data — Система архивации

### Цель
Автоматически архивировать данные пациентов с подписанными заключениями старше N дней на файловый сервер, освобождая PostgreSQL.

### Архитектура

**Hot (PostgreSQL):** Пациенты со статусом ISSUED < 30 дней или любой активный статус. Флаг `archived=false`.

**Cold (Файловый сервер):** Пациенты с ISSUED > 30 дней, экспортированные в JSON + PDF.

**Процесс:**
- Фоновый scheduler (APScheduler) запускается раз в сутки
- Выбирает пациентов с ISSUED > ARCHIVE_AFTER_DAYS дней
- Сериализует: пациента, все его заказы, отчёты, привязки к DICOM
- Сохраняет на файловый сервер: `/cold_data/archive/{YYYYMM}/{patient_id}/`
- SHA-256 хэш для целостности
- Пометка `archived=true` + `archived_at` в PostgreSQL

### Модели
- `archive_queue` — очередь на архивацию (patient_id, status, created_at)
- `archive_log` — лог архивации (patient_id, archive_path, hash, size, archived_at)

### API
- `POST /api/archive/run` — ручной запуск (ADMIN)
- `GET /api/archive/patients` — список архивированных
- `POST /api/archive/patients/{id}/restore` — восстановить
- `GET /api/archive/patients/{id}` — просмотр архива

### Retention
- `ARCHIVE_AFTER_DAYS=30` — через 30 дней после ISSUED
- `DELETE_ARCHIVED_AFTER_DAYS=365` — автоудаление файлов архива

---

## 2. AI Assistant — Помощник написания заключений

### Цель
Локальный AI-ассистент для радиолога через Ollama на CPU (GPU не требуется).

### Подход
Используем Ollama с маленькими моделями (Qwen2.5-1.5B или Llama 3.2-1B) на CPU. Никаких внешних API.

### Функции

**А. Генерация черновика заключения:**
- Кнопка «AI Draft» в редакторе отчёта
- Отправляет на бэкенд: modality, body_part, clinical_notes, protocol_template
- Бэкенд через Ollama API генерирует description_text + conclusion_text
- Радиолог редактирует/подтверждает

**Б. Подсказка МКБ-10:**
- По тексту conclusion_text — AI предлагает подходящие коды МКБ-10

**В. Автовыбор шаблона:**
- По modality + body_part AI рекомендует подходящий шаблон протокола

### Компоненты

| Компонент | Описание |
|---|---|
| `backend/app/services/ollama_client.py` | HTTP-клиент к Ollama API |
| `backend/app/api/ai.py` | `/api/ai/draft`, `/api/ai/icd10`, `/api/ai/template` |
| `backend/app/schemas/ai.py` | Pydantic схемы запросов/ответов AI |
| `docker-compose.yml` | + сервис `ollama` (CPU-only) |

### Deployment
- Docker-контейнер ollama/ollama с CPU-only
- При старте загружает модель: `ollama pull qwen2.5:1.5b`
- Backend общается с Ollama через REST API на порту 11434

---

## 3. GitHub интеграция — VoxRad (голосовой ввод)

### Цель
Добавить голосовой диктант для заключений через VoxRad.

### Подход
VoxRad — open-source Python-приложение для голосового ввода в радиологии. Работает с локальными ASR (Whisper) + LLM.

### Интеграция
- VoxRad запускается как отдельный сервис (sidecar контейнер)
- Интеграция через REST API: отправляем текст из VoxRad → вставляем в форму заключения
- Либо встраиваем микрофонный виджет на фронтенд через WebRTC

---

## Приоритет реализации

1. **Hot/Cold Data** — независимый модуль, сразу даёт профит
2. **AI Assistant (Ollama)** — CPU-only, без GPU
3. **VoxRad** — если нужен голосовой ввод
