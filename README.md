# Запуск системы

Система состоит из двух сервисов и инфраструктуры, поднимаемых единым `docker-compose.yml` в корне репозитория.

```
user_service   — веб-интерфейс + API, работает с вакансиями и заявками (порт 8000)
agent_service  — LLM-агент анализа резюме (порт 8001)

PostgreSQL     — база данных user_service
MinIO          — хранилище резюме
Kafka          — очередь между сервисами
Kafka UI       — браузерный интерфейс Kafka (порт 8080)
Phoenix        — трассировка LLM-вызовов (порт 6006)
```

## Быстрый старт

```bash
# предварительно положите .env файл в корень директории по описанию ниже
docker compose up --build
```

После запуска:

| Сервис | URL |
|---|---|
| user_service (UI + API) | http://localhost:8000 |
| agent_service (API) | http://localhost:8001 |
| Kafka UI | http://localhost:8080 |
| Phoenix | http://localhost:6006 |
| MinIO Console | http://localhost:9001 |

---

## Переменные окружения

#### PostgreSQL

| Переменная | По умолчанию | Описание |
|---|---|---|
| `POSTGRES_USER` | `hruser` | Пользователь БД |
| `POSTGRES_PASSWORD` | `hrpassword` | Пароль БД |
| `POSTGRES_DB` | `hrdb` | Имя базы данных |

#### MinIO

| Переменная | По умолчанию | Описание |
|---|---|---|
| `S3_ACCESS_KEY` | `minioadmin` | Access key |
| `S3_SECRET_KEY` | `minioadmin` | Secret key |
| `RESUME_PDF_BUCKET` | `resumes` | Бакет для резюме |

#### user_service

| Переменная | Обязательна | Описание |
|---|---|---|
| `DATABASE_URL` | да | SQLAlchemy URL: `postgresql+asyncpg://user:pass@db:5432/db` |
| `S3_ENDPOINT_URL` | да | Адрес MinIO: `http://minio:9000` |
| `SAVE_LOCAL` | нет | Сохранять текст резюме локально в `./local_resume_texts` (default: `false`) |
| `LOG_LEVEL` | нет | Уровень логирования (default: `INFO`) |

#### agent_service

| Переменная | Обязательна | Описание |
|---|---|---|
| `LLM_PROVIDER` | да | `gigachat` или `openai` |
| `LLM_API_KEY` | да | Credentials GigaChat или API key OpenAI |
| `LLM_MODEL` | да | Имя модели, например `GigaChat-MAX` или `gpt-4o` |
| `LLM_BASE_URL` | нет | Для OpenAI-совместимых провайдеров (DeepSeek, vLLM и т.п.) |

**GigaChat — дополнительные настройки** (игнорируются при `LLM_PROVIDER=openai`):

| Переменная | По умолчанию | Описание |
|---|---|---|
| `GIGACHAT_VERIFY_SSL` | `false` | Проверять SSL-сертификат |
| `GIGACHAT_MAX_RETRIES` | `3` | Повторных попыток при rate limit |
| `GIGACHAT_RETRY_BASE_SECONDS` | `1.0` | База экспоненциального backoff (секунды) |
| `GIGACHAT_MIN_REQUEST_INTERVAL_SECONDS` | `0.35` | Минимальный интервал между запросами |

**Веса рейтинга** — все четыре обязательны. `MUST_HAVE + IMPORTANT + NICE_TO_HAVE` должны давать в сумме `1.0`:

| Переменная | Пример |
|---|---|
| `RATING_RESPONSIBILITIES_WEIGHT` | `0.4` |
| `RATING_MUST_HAVE_SKILLS_WEIGHT` | `0.5` |
| `RATING_IMPORTANT_SKILLS_WEIGHT` | `0.3` |
| `RATING_NICE_TO_HAVE_SKILLS_WEIGHT` | `0.2` |

**Граф и тайминги:**

| Переменная | По умолчанию | Описание |
|---|---|---|
| `MAX_ARBITR_ITERATIONS` | `2` | Максимум итераций арбитра |
| `MAX_STRUCTURE_ITERATIONS` | `2` | Максимум итераций структурной валидации |
| `ANALYSIS_TIMEOUT_SECONDS` | `180` | Таймаут одного анализа |

**Observability:**

| Переменная | По умолчанию | Описание |
|---|---|---|
| `PHOENIX_ENABLED` | `false` | Отправлять трассировку в Phoenix |
| `PHOENIX_ENDPOINT` | `http://phoenix:6006/v1/traces` | OTLP-эндпоинт |

#### Kafka

| Переменная | По умолчанию | Описание |
|---|---|---|
| `KAFKA_BOOTSTRAP_SERVERS` | `kafka:9092` | Адрес брокера |
| `KAFKA_ANALYSIS_REQUESTS_TOPIC` | `analysis_requests` | Топик входящих заявок |
| `KAFKA_ANALYSIS_RESULTS_TOPIC` | `analysis_results` | Топик результатов |
| `USER_SERVICE_KAFKA_CONSUMER_GROUP` | `user-service-group` | Consumer group user_service |
| `AGENT_SERVICE_KAFKA_CONSUMER_GROUP` | `agent_service` | Consumer group agent_service |
| `KAFKA_ENABLED` | `true` | Включить Kafka-транспорт в agent_service |

> Когда `KAFKA_ENABLED=false`, agent_service работает в mock-режиме: запросы принимаются через HTTP `/mock/analysis/request`, результаты хранятся в памяти.

#### Пример корневого `.env`

```dotenv
# ── PostgreSQL ───────────────────────────────────────────────────────────────
POSTGRES_USER=hruser
POSTGRES_PASSWORD=hrpassword
POSTGRES_DB=hrdb

# ── MinIO ────────────────────────────────────────────────────────────────────
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin
RESUME_PDF_BUCKET=resumes

# ── user_service ─────────────────────────────────────────────────────────────
DATABASE_URL=postgresql+asyncpg://hruser:hrpassword@db:5432/hrdb
S3_ENDPOINT_URL=http://minio:9000
SAVE_LOCAL=true
LOG_LEVEL=INFO

# ── agent_service ─────────────────────────────────────────────────────────────
LLM_PROVIDER=gigachat
LLM_API_KEY=<ваш_api_key>
LLM_MODEL=GigaChat-MAX
# LLM_BASE_URL=

GIGACHAT_VERIFY_SSL=false
GIGACHAT_MAX_RETRIES=3
GIGACHAT_RETRY_BASE_SECONDS=1.0
GIGACHAT_MIN_REQUEST_INTERVAL_SECONDS=0

MAX_ARBITR_ITERATIONS=2
MAX_STRUCTURE_ITERATIONS=2
ANALYSIS_TIMEOUT_SECONDS=180

RATING_RESPONSIBILITIES_WEIGHT=0.4
RATING_MUST_HAVE_SKILLS_WEIGHT=0.5
RATING_IMPORTANT_SKILLS_WEIGHT=0.3
RATING_NICE_TO_HAVE_SKILLS_WEIGHT=0.2

PHOENIX_ENABLED=true
PHOENIX_ENDPOINT=http://phoenix:6006/v1/traces

KAFKA_ENABLED=true

# ── Kafka ─────────────────────────────────────────────────────────────
KAFKA_BOOTSTRAP_SERVERS=kafka:9092
KAFKA_ANALYSIS_REQUESTS_TOPIC=analysis_requests
KAFKA_ANALYSIS_RESULTS_TOPIC=analysis_results
USER_SERVICE_KAFKA_CONSUMER_GROUP=user-service-group
AGENT_SERVICE_KAFKA_CONSUMER_GROUP=agent_service
```

---

### Запуск сервисов по отдельности

Каждый сервис можно запустить отдельно со своим `docker-compose.yml`. В этом случае используются собственные `.env` файлы сервиса. Примеры ниже.

#### `user_service/.env`

```dotenv
DATABASE_URL=postgresql+asyncpg://hruser:hrpassword@db:5432/hrdb

S3_ENDPOINT_URL=http://minio:9000
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin
RESUME_PDF_BUCKET=resumes
SAVE_LOCAL=true

KAFKA_BOOTSTRAP_SERVERS=kafka:9092
KAFKA_ANALYSIS_REQUESTS_TOPIC=analysis_requests
KAFKA_ANALYSIS_RESULTS_TOPIC=analysis_results
KAFKA_CONSUMER_GROUP=user-service-group

LOG_LEVEL=INFO
```

#### `agent_service/.env`

```dotenv
LLM_PROVIDER=gigachat
LLM_API_KEY=<ваш_api_key>
LLM_MODEL=GigaChat-MAX
# LLM_BASE_URL=

GIGACHAT_VERIFY_SSL=false
GIGACHAT_MAX_RETRIES=3
GIGACHAT_RETRY_BASE_SECONDS=1.0
GIGACHAT_MIN_REQUEST_INTERVAL_SECONDS=0

MAX_ARBITR_ITERATIONS=2
MAX_STRUCTURE_ITERATIONS=2
ANALYSIS_TIMEOUT_SECONDS=180

RATING_RESPONSIBILITIES_WEIGHT=0.4
RATING_MUST_HAVE_SKILLS_WEIGHT=0.5
RATING_IMPORTANT_SKILLS_WEIGHT=0.3
RATING_NICE_TO_HAVE_SKILLS_WEIGHT=0.2

PHOENIX_ENABLED=true
PHOENIX_ENDPOINT=http://phoenix:6006/v1/traces

KAFKA_ENABLED=true
KAFKA_BOOTSTRAP_SERVERS=kafka:9092
KAFKA_ANALYSIS_REQUESTS_TOPIC=analysis_requests
KAFKA_ANALYSIS_RESULTS_TOPIC=analysis_results
KAFKA_CONSUMER_GROUP=agent_service
```

