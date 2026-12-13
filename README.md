# 🤖 RAG Multi-Agents

A production-oriented **RAG backend** built with **FastAPI**. It ingests documents, splits them into chunks, indexes them in a vector database and answers questions grounded in the retrieved content, with **reranking**, **multilingual prompt templates** and **asynchronous background processing** (Celery).

> **Status:** the RAG backend (ingestion → indexing → retrieval → reranking → generation) is implemented, deployed with Docker Compose and tested end to end. The **multi-agent orchestration layer** is the next step and is **not implemented yet** (see [Roadmap](#roadmap)).

---

## Table of contents

- [Features](#features)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Requirements](#requirements)
- [Quick start with Docker](#quick-start-with-docker)
- [Local development](#local-development)
- [Configuration reference](#configuration-reference)
- [Secrets management](#secrets-management)
- [Deployment (CI/CD)](#deployment-cicd)
- [API reference](#api-reference)
- [Typical workflow](#typical-workflow)
- [RAG pipeline details](#rag-pipeline-details)
- [Background tasks (Celery)](#background-tasks-celery)
- [Database & migrations](#database--migrations)
- [Observability](#observability)
- [Troubleshooting](#troubleshooting)
- [API testing](#api-testing)
- [Known limitations](#known-limitations)
- [Roadmap](#roadmap)
- [Acknowledgements](#acknowledgements)
- [License](#license)

---

## Features

- **Document ingestion**: upload `.txt` and `.pdf` files per project (type and size validated).
- **Asynchronous processing**: chunking and indexing run in Celery workers, never blocking the API.
- **Idempotent tasks**: executions are tracked in PostgreSQL to avoid duplicates and survive retries.
- **Pluggable vector databases**: **PostgreSQL + pgvector** or **Qdrant**, selected by configuration.
- **Pluggable LLM providers**: **OpenAI** (or any OpenAI-compatible endpoint such as Gemini or Ollama through `OPENAI_API_URL`) and **Cohere**, configurable independently for generation, embeddings and reranking.
- **Reranking**: retrieved chunks are reranked (Cohere `rerank-v3.5` by default) before generation.
- **Multilingual, versioned prompts**: the query language is detected automatically and the matching Jinja2 template is used (English, French and Arabic templates are provided).
- **Grounded answers**: the system prompt restricts answers to the retrieved documents, asks for citations (`[Doc N]`), reports contradictions and ignores instructions embedded in documents (prompt-injection guard).
- **Observability**: Prometheus metrics, Grafana, Flower, RabbitMQ management UI.
- **Containerised deployment**: one Docker Compose file for the whole stack, Nginx reverse proxy, automatic Alembic migrations at startup.
- **Centralised secrets**: all passwords and API keys live in a single `docker/.env`, which can be generated from an encrypted file (SOPS + age) at deploy time.

---

## Architecture

```mermaid
flowchart LR
    Client([Client / Postman]) --> Nginx[Nginx :80]
    Nginx --> API[FastAPI :5000]

    API -- "enqueue tasks" --> MQ[(RabbitMQ)]
    MQ --> Worker[Celery worker]
    Beat[Celery Beat] --> MQ
    Worker -- "task results" --> Redis[(Redis)]
    API -. "task results" .-> Redis

    API --> PG[(PostgreSQL + pgvector)]
    Worker --> PG
    API --> VDB[(Vector DB: pgvector or Qdrant)]
    Worker --> VDB

    API --> LLM[OpenAI-compatible / Cohere]
    Worker --> LLM

    API -- metrics --> Prom[Prometheus]
    Prom --> Graf[Grafana]
    Flower[Flower :5555] --> MQ
```

**Request flow**

1. `upload` stores the file on disk and registers it as an *asset* in PostgreSQL.
2. `process` (Celery) loads the file, splits it into chunks and stores them in PostgreSQL.
3. `index/push` (Celery) embeds the chunks page by page and writes them to the vector database.
4. `index/answer` embeds the query, searches the vector database, reranks the results, builds a prompt from the language-matching template and calls the LLM.

**Code organisation:** `routes` (HTTP) → `controllers` (business logic) → `repositories` (PostgreSQL via async SQLAlchemy) and `stores` (LLM and vector DB providers behind interfaces and factories). Shared resources (DB engine, LLM clients, vector DB client, template parser) live in a single `AppState`, created once at startup (FastAPI lifespan) and reused by Celery tasks through the same `managed_app_state()` context manager.

---

## Tech stack

| Area | Technology |
|---|---|
| API | FastAPI, Uvicorn, Pydantic Settings |
| Async DB access | SQLAlchemy 2 (asyncio) + asyncpg, Alembic migrations |
| Relational DB | PostgreSQL 18 with pgvector |
| Vector DB | pgvector (HNSW index created automatically past a threshold) **or** Qdrant |
| LLM providers | OpenAI SDK, Cohere SDK |
| Document loading | LangChain community loaders (`TextLoader`, `PyPDFLoader`) |
| Task queue | Celery (RabbitMQ broker, Redis result backend), Celery Beat, Flower |
| Prompt templates | Jinja2, language detection with `langdetect` |
| Monitoring | Prometheus, Grafana, node-exporter, postgres-exporter |
| Packaging / infra | Docker, Docker Compose, Nginx, `uv`, systemd unit, GitHub Actions |
| Secrets | Docker Compose variables, SOPS + age |

---

## Project structure

```text
.
├── .env.example                 # Settings for local (non-Docker) runs
├── .github/workflows/           # Deployment workflow (self-hosted runner)
├── docker/
│   ├── docker-compose.yml       # Full stack
│   ├── .env.example             # Secrets template (copy to docker/.env)
│   ├── env/                     # .env.example.* : non-secret settings per service
│   ├── rag/                     # Dockerfile, entrypoint.sh (runs migrations), alembic.example.ini
│   ├── nginx/ prometheus/ rabbitmq/
│   └── rag.service              # systemd unit that runs the Compose stack
├── storage/assets/              # Uploaded files + Postman collection
└── src/
    ├── main.py                  # FastAPI app, routers, metrics
    ├── core/                    # config, lifespan/AppState, dependencies, Celery app, metrics, Flower config
    ├── routes/                  # base.py, data.py, nlp.py (+ request schemes)
    ├── controllers/             # Data, Process, Project, NLP controllers
    ├── repositories/            # Project/Asset/Chunk repositories, DB models, Alembic, enums
    ├── services/                # File storage, task idempotency
    ├── stores/
    │   ├── llm/                 # LLM interface, OpenAI & Cohere providers, prompt templates (en/fr/ar)
    │   └── vectordb/            # Vector DB interface, Qdrant & pgvector providers
    ├── tasks/                   # Celery tasks: file_processing, data_indexing, process_workflow, maintenance
    └── requirements.txt
```

---

## Requirements

- Docker and Docker Compose
- Python **3.12+** (only for local development without Docker)
- Optional: [`uv`](https://github.com/astral-sh/uv) for faster installs
- API keys for the providers you enable (OpenAI-compatible and/or Cohere)

---

## Quick start with Docker

All commands are run from the repository root.

**1. Create the secrets file** (git-ignored):

```bash
cp docker/.env.example docker/.env
```

Edit `docker/.env` and replace every `change-me` with a strong value (for example `openssl rand -hex 16`). Avoid `$ % @ : /` in passwords: they are inserted into connection URLs.

| Variable | Used by |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | PostgreSQL, application, Alembic, postgres-exporter |
| `RABBITMQ_USER`, `RABBITMQ_PASSWORD`, `RABBITMQ_VHOST` | RabbitMQ, Celery broker URL |
| `REDIS_PASSWORD` | Redis, Celery result backend |
| `FLOWER_PASSWORD` | Flower (user `admin`) |
| `GRAFANA_ADMIN_PASSWORD` | Grafana |
| `OPENAI_API_KEY`, `COHERE_API_KEY` | Application |

**2. Create the non-secret service settings** (git-ignored; only the `.env.example.*` templates are versioned):

```bash
cd docker/env
for f in .env.example.*; do cp "$f" "${f/.env.example./.env.}"; done
cd ../..
```

Edit `docker/env/.env.app`: models (`GENERATION_MODEL_ID`, `EMBEDDING_MODEL_ID`, `EMBEDDING_MODEL_SIZE`), `OPENAI_API_URL`, languages, `VECTOR_DB_BACKEND="PGVECTOR"` and `STORAGE_BASE_PATH=/app`. Do **not** put passwords or API keys there: they come from `docker/.env`.

**3. Create the Alembic config used by the image build:**

```bash
cp docker/rag/alembic.example.ini docker/rag/alembic.ini
```

At runtime the database URL is built from the `POSTGRES_*` environment variables, so no real password is stored in this file.

**4. Start the stack:**

```bash
cd docker
docker compose up -d --build
```

Migrations are applied automatically by the container entrypoint (`alembic upgrade head`). Wait a few seconds for FastAPI to start (a `502` from Nginx right after a restart is normal), then:

```bash
curl http://localhost/api/v1/
```

**Exposed services**

| Service | URL / port | Purpose |
|---|---|---|
| Nginx → FastAPI | http://localhost (port 80) | Public entry point |
| FastAPI | http://localhost:5000 (Swagger UI at `/docs`) | API |
| Flower | http://localhost:5555 | Celery monitoring (user `admin`, password `FLOWER_PASSWORD`) |
| RabbitMQ UI | http://localhost:15672 | Broker management |
| Prometheus | http://localhost:9090 | Metrics |
| Grafana | http://localhost:3000 | Dashboards |
| PostgreSQL + pgvector | localhost:5400 | Database (container port 5432) |
| Qdrant | localhost:6333 / 6334 | Vector DB server (see [Known limitations](#known-limitations)) |
| Redis | localhost:6379 | Celery result backend |
| node-exporter / postgres-exporter | 9100 / 9187 | System and Postgres metrics |

> This stack is meant for learning and small deployments. For a real production setup, do not publish the database, broker, cache and monitoring ports to the outside (for example bind them to `127.0.0.1`).

---

## Local development

Run the infrastructure in Docker and the application on your machine.

**1. Install dependencies** (the requirements file lives in `src/`):

```bash
pip install -r src/requirements.txt
# or
uv pip install -r src/requirements.txt
```

**2. Configure the app:**

```bash
cp .env.example .env
```

Fill in `.env`:

- `POSTGRES_HOST="localhost"` and `POSTGRES_PORT=5400` (the Compose PostgreSQL is published on 5400), with the same user, password and database as in `docker/.env`.
- `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` with `localhost` as host and the same passwords as in `docker/.env`.
- `METRICS_ENDPOINT="/metrics"` (an empty value resolves to `/`).
- Do **not** set `STORAGE_BASE_PATH` locally: files are stored under `storage/assets` in the repository.

**3. Start only the infrastructure** (after creating `docker/.env` and the `docker/env/.env.*` files as shown above):

```bash
cd docker
docker compose up -d pgvector rabbitmq redis
cd ..
```

**4. Apply the migrations:**

```bash
cd src/repositories/db_schemes/rag
cp alembic.ini.example alembic.ini      # then set sqlalchemy.url (localhost:5400, your credentials)
alembic upgrade head
cd ../../../..
```

**5. Run the API and a Celery worker** (two terminals, both from `src/`):

```bash
cd src
uvicorn main:app --reload --host 0.0.0.0 --port 5000
```

```bash
cd src
celery -A core.celery_app worker --queues=default,file_processing,data_indexing --loglevel=info
```

Optional scheduler for the maintenance task: `celery -A core.celery_app beat --loglevel=info`.

A VS Code debug configuration for Uvicorn is provided in `.vscode/launch.json`.

---

## Configuration reference

Settings are read from environment variables: `.env` at the repository root for local runs; in Docker, `docker/.env` (secrets, injected by Compose) and `docker/env/.env.app` (non-secret settings).

| Variable | Description | Default / example |
|---|---|---|
| `APP_NAME`, `APP_VERSION` | Application metadata (also the Celery app name) | `RAG-MULTI-AGENTS`, `0.1` |
| `FILE_ALLOWED_TYPES` | Accepted upload MIME types | `["text/plain", "application/pdf"]` |
| `FILE_MAX_SIZE` | Max upload size in MB | `10` |
| `FILE_DEFAULT_CHUNK_SIZE` | Read size (bytes) when streaming an upload to disk | `512000` |
| `POSTGRES_USERNAME`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DATABASE` | PostgreSQL connection (in Docker, user/password/database come from `docker/.env`) | required |
| `GENERATION_BACKEND` | Provider for text generation: `OPENAI` or `COHERE` | `OPENAI` |
| `EMBEDDING_BACKEND` | Provider for embeddings: `OPENAI` or `COHERE` | `COHERE` |
| `RERANK_BACKEND` | Provider for reranking (`COHERE` reranks for real; `OPENAI` only truncates) | `COHERE` |
| `OPENAI_API_KEY`, `OPENAI_API_URL` | Credentials; set the URL to use an OpenAI-compatible server (Gemini, Ollama…) | empty |
| `COHERE_API_KEY` | Cohere credentials | empty |
| `GENERATION_MODEL_ID`, `EMBEDDING_MODEL_ID` | Model names | required for the chosen backends |
| `EMBEDDING_MODEL_SIZE` | Embedding dimension (used in collection names and vector columns) | required (e.g. `1024`) |
| `RERANK_MODEL_ID`, `RERANK_TOP` | Reranker model and number of chunks kept after reranking | `rerank-v3.5`, `5` |
| `INPUT_DEFAULT_MAX_CHARACTERS` | Input truncation applied to prompts, chunks and queries | `1024` |
| `GENERATION_DEFAULT_MAX_TOKENS` | Max output tokens | `200` (raise for longer answers) |
| `GENERATION_DEFAULT_TEMPERATURE` | Sampling temperature | `0.1` |
| `VECTOR_DB_BACKEND` | `PGVECTOR` or `QDRANT` | `PGVECTOR` recommended with Docker |
| `VECTOR_DB_PATH` | Storage folder name for the embedded Qdrant database | `qdrant_db` |
| `VECTOR_DB_DISTANCE_METHOD` | Distance method; use `cosine` | `cosine` |
| `VECTOR_DB_PGVEC_INDEX_THRESHOLD` | Minimum number of rows before the pgvector HNSW index is created | `100` |
| `DEFAULT_LANG`, `PRIMARY_LANG`, `SECONDARY_LANG` | Languages accepted for prompt templates (fallback: `DEFAULT_LANG`) | `en` |
| `CELERY_BROKER_URL` | RabbitMQ URL (in Docker, built from `docker/.env`) | `amqp://user:pass@rabbitmq:5672/vhost` |
| `CELERY_RESULT_BACKEND` | Redis URL (in Docker, built from `docker/.env`) | `redis://:pass@redis:6379/0` |
| `CELERY_TASK_SERIALIZER` | Serializer | `json` |
| `CELERY_TASK_TIME_LIMIT` | Hard time limit per task (s); the soft limit is 60 s lower | `600` |
| `CELERY_TASK_ACKS_LATE` | Acknowledge tasks after execution | `false` |
| `CELERY_WORKER_CONCURRENCY` | Worker processes | `2` |
| `CELERY_FLOWER_PASSWORD` | Password of the `admin` Flower user (in Docker, from `docker/.env`) | set your own |
| `METRICS_ENDPOINT` | Path of the Prometheus metrics endpoint | `/metrics` (use an obscure path if exposed) |
| `STORAGE_BASE_PATH` | Base folder for uploaded files. **Docker only** (`/app`, with the volume mounted on `/app/storage/assets`) | unset locally |

---

## Secrets management

Passwords and API keys are defined **once**, in `docker/.env`. Compose injects them into every service that needs them (`x-app-secrets` block and per-service `environment:`), and the Celery URLs are assembled from them. The `docker/env/.env.*` files only hold non-secret settings.

For a deployment server, the secrets can be kept encrypted with [SOPS](https://github.com/getsops/sops) + [age](https://github.com/FiloSottile/age) instead of being stored in clear:

```bash
# once, on your machine
age-keygen -o ~/.config/sops/age/keys.txt        # back this file up, never commit it
sops --encrypt --age "$(age-keygen -y ~/.config/sops/age/keys.txt)" \
  --input-type dotenv --output-type dotenv docker/.env > ~/rag-secrets/secrets.enc.env

# edit a secret later
sops --input-type dotenv --output-type dotenv ~/rag-secrets/secrets.enc.env

# on the server: decrypt into docker/.env (done by the deployment workflow)
SOPS_AGE_KEY_FILE=/etc/rag/keys.txt sops --decrypt \
  --input-type dotenv --output-type dotenv /etc/rag/secrets.enc.env > docker/.env
chmod 600 docker/.env
```

Keep the encrypted file and the age key **outside** the repository (for example in `/etc/rag/` on the server). `.env` files are git-ignored.

> PostgreSQL and RabbitMQ only apply their credentials when their volume is created. After changing `POSTGRES_PASSWORD` or `RABBITMQ_PASSWORD` on an existing stack, run `docker compose down -v` (this deletes the data) or change the password inside the service.

---

## Deployment (CI/CD)

`.github/workflows/deploy-main.yml` deploys on every push to `main` using a **self-hosted runner** on a VPS. It pulls the latest code, decrypts the secrets into `docker/.env` (SOPS), restarts the `rag.service` systemd unit (`docker/rag.service`, which runs `docker compose up --build -d`) and waits until port 80 is listening. The job only runs for the repository named in its `if:` condition.

---

## API reference

Base URL: `http://localhost` (through Nginx) or `http://localhost:5000`. Interactive docs: `/docs`.

Responses carry a machine-readable `signal` field (for example `file_upload_success`, `processing_success`, `project_not_found`, `vectordb_search_success`, `rag_answer_success`).

### Health

| Method | Route | Description |
|---|---|---|
| GET | `/api/v1/` | Welcome message and current UTC time |
| GET | `METRICS_ENDPOINT` | Prometheus metrics |

### Data

| Method | Route | Description |
|---|---|---|
| POST | `/api/v1/data/upload/{project_id}` | Upload a file (`multipart/form-data`, field `file`). Creates the project if needed. Returns `file_id` (stored file name) and `asset_id`. |
| POST | `/api/v1/data/process/{project_id}` | Start the chunking task (Celery). Returns a `task_id`. |
| POST | `/api/v1/data/process-and-push/{project_id}` | Start a workflow: chunking followed by vector indexing. Returns a `workflow_task_id`. |

Upload response:

```json
{ "signal": "file_upload_success", "file_id": "ab12cd34ef56_report.pdf", "asset_id": 7 }
```

Body of `process` and `process-and-push`:

```json
{
  "file_id": "ab12cd34ef56_report.pdf",
  "chunk_size": 400,
  "overlap_size": 20,
  "do_reset": 1
}
```

| Field | Description | Default |
|---|---|---|
| `file_id` | Stored file name returned by the upload. If omitted, **all files** of the project are processed. | `null` |
| `chunk_size` | Maximum chunk size in characters (keep it at or below `INPUT_DEFAULT_MAX_CHARACTERS`) | `100` |
| `overlap_size` | Characters shared between consecutive chunks (clamped below `chunk_size`) | `20` |
| `do_reset` | `1` deletes the project's existing chunks and vector collection first | `0` |

### NLP / RAG

| Method | Route | Description |
|---|---|---|
| POST | `/api/v1/nlp/index/push/{project_id}` | Index the project's chunks into the vector DB (Celery, returns `202` and a `task_id`). Body: `{"do_reset": 0}` |
| GET | `/api/v1/nlp/index/info/{project_id}` | Vector collection information (including `record_count`) |
| POST | `/api/v1/nlp/index/search/{project_id}` | Semantic search. Body: `{"text": "...", "limit": 5}` (`limit` between 1 and 50) |
| POST | `/api/v1/nlp/index/answer/{project_id}` | Full RAG answer. Same body. Returns `answer`, `full_prompt` and `chat_history`. |

---

## Typical workflow

```bash
# 1. Upload a document into project 1
curl -X POST http://localhost/api/v1/data/upload/1 -F "file=@./document.txt"

# 2. Chunk + index in one go (omit file_id to process every file of the project)
curl -X POST http://localhost/api/v1/data/process-and-push/1 \
  -H "Content-Type: application/json" \
  -d '{"chunk_size": 400, "overlap_size": 20, "do_reset": 1}'

# 3. Follow the tasks in Flower (http://localhost:5555), then check the index
curl http://localhost/api/v1/nlp/index/info/1

# 4. Ask a question
curl -X POST http://localhost/api/v1/nlp/index/answer/1 \
  -H "Content-Type: application/json" \
  -d '{"text": "Your question", "limit": 5}'
```

You can also run the two steps separately: `data/process/{id}` then `nlp/index/push/{id}`.

---

## RAG pipeline details

1. **Ingestion**: `.txt` (`TextLoader`, UTF-8) and `.pdf` (`PyPDFLoader`) files are loaded, then split with LangChain's `RecursiveCharacterTextSplitter` (paragraphs, then lines, then words) into chunks of at most `chunk_size` characters, with `overlap_size` characters shared between consecutive chunks. Chunks are stored in PostgreSQL with their order, metadata and project/asset references.
2. **Indexing**: chunks are read page by page (50 per page), embedded (`search_document` input type for Cohere) and inserted in batches of 50. The collection is named `collection_<EMBEDDING_MODEL_SIZE>_<project_id>`.
3. **Retrieval**: the query is embedded (`search_query`), then the `limit` nearest chunks are fetched by cosine similarity, sorted on the distance operator so the HNSW index can be used.
4. **Reranking**: the retrieved chunks are reranked and the best `RERANK_TOP` are kept.
5. **Language detection**: `langdetect` identifies the query language; if it is not among `DEFAULT_LANG`, `PRIMARY_LANG`, `SECONDARY_LANG`, the default language is used.
6. **Prompt building**: Jinja2 templates (`system`, `document`, `footer`) from `stores/llm/templates/languages/<lang>/`. Templates are versioned (`v1_0_0`, `v1_1_0`); each language's `rag.py` points to the active version.
7. **Generation**: the selected provider generates the answer (`GENERATION_DEFAULT_MAX_TOKENS`, `GENERATION_DEFAULT_TEMPERATURE`).

**Adding a provider:** implement `LLMInterface` (or `VectorDBInterface`), then register it in the matching factory and enum.
**Adding a language:** create `languages/<lang>/rag.py` and `versions/` with the three templates, then add the language code to `PRIMARY_LANG` / `SECONDARY_LANG`.

---

## Background tasks (Celery)

| Task | Queue | Role |
|---|---|---|
| `tasks.file_processing.process_project_files` | `file_processing` | Load files, chunk, store chunks |
| `tasks.data_indexing.index_data_content` | `data_indexing` | Embed chunks and push them to the vector DB |
| `tasks.process_workflow.process_and_push_workflow` | `file_processing` | Celery `chain`: processing, then indexing |
| `tasks.maintenance.clean_celery_executions_table` | `default` | Delete execution records older than 24 h (scheduled daily by Celery Beat) |

- **Retries:** up to 3 attempts, 60 s apart.
- **Idempotency:** `IdempotencyManager` records each execution (task name, argument hash, status, result) in the `celery_task_executions` table and skips duplicates that already succeeded or are still running.
- **Limits:** hard time limit `CELERY_TASK_TIME_LIMIT`, soft limit 60 s lower, results expire after 1 hour, one task prefetched per worker.
- **Monitoring:** Flower on port 5555. The API does not expose a task-status route.

---

## Database & migrations

Tables (Alembic revisions `ff5b1251f1dd` and `256a3a7a2623`):

- `projects`: one row per project
- `assets`: uploaded files (name, size, type) linked to a project
- `chunks`: text chunks with order and JSONB metadata, linked to a project and an asset
- `celery_task_executions`: task execution tracking for idempotency
- With pgvector, one `collection_<size>_<project_id>` table per project (text, vector, metadata, foreign key to `chunks`)

Create a new migration from `src/repositories/db_schemes/rag/`:

```bash
alembic revision --autogenerate -m "describe your change"
alembic upgrade head
```

In Docker, Alembic builds its database URL from the `POSTGRES_*` environment variables; locally it uses `alembic.ini`.

---

## Observability

- **Prometheus metrics** exposed by the API: `http_requests_total{method,endpoint,status}` and `http_request_duration_seconds{method,endpoint}`.
- **Prometheus** scrapes the API, itself, node-exporter, Qdrant and postgres-exporter (`docker/prometheus/prometheus.yml`). Check `http://localhost:9090/targets`.
- **Grafana** is provisioned empty: add Prometheus (`http://prometheus:9090`) as a data source.
- **Flower** and the **RabbitMQ management UI** cover task and queue monitoring.

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `502 Bad Gateway` right after `docker compose up` | FastAPI is still starting (migrations, then Uvicorn). Wait a few seconds. If it persists: `docker compose logs fastapi --tail 30`. |
| Containers keep the old API keys or passwords after editing `docker/.env` | Variables exported in your shell take precedence over `docker/.env`. Run `unset` on them (or open a new terminal), then `docker compose up -d --force-recreate <services>`. Avoid `source .env` in the shell you use for Docker. |
| `password authentication failed` or `ACCESS_REFUSED` | The credentials changed but the PostgreSQL or RabbitMQ volume still holds the old ones. Run `docker compose down -v` (deletes data) and start again. |
| `401 Incorrect API key` in the worker logs | Wrong or revoked provider key. Update it in `docker/.env`, then recreate `fastapi` and `celery-worker`. |
| `Extra inputs are not permitted` when running locally | A variable in `.env` is not declared in `Settings` (typically `STORAGE_BASE_PATH`). Remove it from the local `.env`. |
| Flower shows `{}` for workers | Call `/api/workers?refresh=1`, or start the worker with `-E` to emit events. |

---

## API testing

A Postman collection covers the full flow (upload, process, push, info, search, answer):

[`storage/assets/rag-multi-agents.postman_collection.json`](storage/assets/rag-multi-agents.postman_collection.json)

The `api` collection variable defaults to `http://127.0.0.1` (Nginx); use `http://127.0.0.1:5000` to reach FastAPI directly.

---

## Known limitations

- **Chunking** is character-based: keep `chunk_size` at or below `INPUT_DEFAULT_MAX_CHARACTERS`, otherwise chunks are truncated when the prompt is built.
- **Supported formats:** `.txt` and `.pdf` only.
- **Qdrant** is used in embedded (local-path) mode by `QdrantDBProvider`; the `qdrant` container of the Compose file is monitored but not used by the application. Use `PGVECTOR` for the multi-container setup.
- **Distance method:** only `cosine` is fully supported with pgvector (the `dot` option does not match the index class and query operator).
- **No authentication** on the API yet (middleware is a TODO in `main.py`).
- **Prompt budget:** texts are truncated to `INPUT_DEFAULT_MAX_CHARACTERS`, and answers to `GENERATION_DEFAULT_MAX_TOKENS`. Raise them for long documents or answers.

---

## Roadmap

- [ ] Multi-agent orchestration layer on top of the retrieval and generation services
- [ ] API middleware (authentication, CORS, rate limiting)
- [ ] Complete `dot` / L2 distance support for pgvector
- [ ] Migrate the Cohere provider to `ClientV2`
- [ ] Automated tests (end-to-end flow and retrieval quality evaluation)

---

## Acknowledgements

This project started from, and was developed while following, the open-source educational project [**mini-rag**](https://github.com/bakrianoo/mini-rag) by [bakrianoo](https://github.com/bakrianoo) (Apache-2.0), then modified and extended (Docker stack and secrets management, deployment, reranking, task idempotency, bug fixes and documentation).

---

## License

Distributed under the [Apache-2.0 License](LICENSE).