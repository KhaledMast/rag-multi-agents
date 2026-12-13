# RAG Multi-Agents

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![Qdrant](https://img.shields.io/badge/Qdrant-vector%20DB-DC244C)
![Celery](https://img.shields.io/badge/Celery-RabbitMQ%20%2B%20Redis-37814A?logo=celery&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-Apache%202.0-blue)

A production-oriented **Retrieval-Augmented Generation (RAG) backend** built with FastAPI. It ingests documents asynchronously, indexes them in a vector database, and answers questions grounded in the retrieved content, with **multilingual prompts**, **cross-encoder reranking**, **pluggable LLM and vector-store providers**, and a full **observability stack**.

It is designed as the retrieval foundation for a multi-agent orchestration layer (see the [Roadmap](#roadmap)).

---

## Table of contents

- [Features](#features)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Design highlights](#design-highlights)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Observability](#observability)
- [Database migrations](#database-migrations)
- [Deployment](#deployment)
- [Roadmap](#roadmap)
- [License and credits](#license-and-credits)

---

## Features

- **Asynchronous ingestion pipeline**: upload, chunk and index documents (`.txt`, `.pdf`) through Celery workers, with a chained *process → index* workflow.
- **Two interchangeable vector stores**: **PostgreSQL + pgvector** (HNSW index, created lazily once a collection is large enough) or **Qdrant**, selected by configuration.
- **Two interchangeable LLM providers**: **OpenAI** (or any OpenAI-compatible endpoint through `OPENAI_API_URL`) and **Cohere**, selected independently for generation, embeddings and reranking.
- **Reranking**: retrieved candidates are re-scored with Cohere Rerank and trimmed to the best `RERANK_TOP`, with a graceful fallback to the vector-search order if the call fails.
- **Multilingual, versioned prompts**: Jinja2 templates for English, French and Arabic, organized by SemVer version, with automatic query-language detection.
- **Prompt-injection-aware prompting**: retrieved passages are wrapped in `<document>` tags and explicitly treated as data, never as instructions.
- **Idempotent background tasks**: duplicate Celery executions are detected through a hashed-arguments table in PostgreSQL, with retries and a scheduled cleanup job.
- **Observability out of the box**: Prometheus metrics, Grafana, Flower, RabbitMQ management UI, node and Postgres exporters.
- **Containerized deployment**: Docker Compose stack behind Nginx, with Alembic migrations applied automatically at container start.

---

## Architecture

### System overview

```mermaid
flowchart LR
    Client([Client]) --> Nginx[Nginx :80]
    Nginx --> API[FastAPI :5000]

    API -->|enqueue| MQ[(RabbitMQ)]
    MQ --> Worker[Celery workers]
    Beat[Celery Beat] -->|schedule| MQ
    Worker --> Redis[(Redis<br/>results backend)]

    API --> PG[(PostgreSQL<br/>projects, assets, chunks,<br/>task executions)]
    Worker --> PG

    API --> VDB[(Vector store<br/>pgvector or Qdrant)]
    Worker --> VDB

    API --> LLM{{OpenAI / Cohere<br/>generation, embeddings, rerank}}
    Worker --> LLM

    API -. /metrics .-> Prom[Prometheus]
    Prom --> Graf[Grafana]
    Flower[Flower] -.-> MQ
```

### Ingestion flow

```mermaid
sequenceDiagram
    participant C as Client
    participant A as FastAPI
    participant Q as RabbitMQ
    participant W as Celery worker
    participant D as PostgreSQL
    participant V as Vector store
    participant E as Embedding provider

    C->>A: POST /data/upload/{project_id}
    A->>D: create project (if needed) + asset
    A-->>C: file_id, asset_id

    C->>A: POST /data/process-and-push/{project_id}
    A->>Q: enqueue workflow (chain)
    A-->>C: workflow_task_id

    Q->>W: process_project_files
    W->>D: idempotency check, load file, split into chunks
    W->>D: store chunks
    Q->>W: index_data_content
    W->>D: read chunks (paginated)
    W->>E: embed chunks
    W->>V: create collection + insert vectors
```

### Question-answering flow

```mermaid
flowchart LR
    Q[User question] --> L[Language detection]
    Q --> EQ[Embed query]
    EQ --> S[Vector search<br/>top-k]
    S --> R[Rerank<br/>top RERANK_TOP]
    R --> P[Build prompt<br/>versioned Jinja2 template]
    L --> P
    P --> G[LLM generation]
    G --> A[Answer + prompt + history]
```

---

## Tech stack

| Layer | Technology |
|---|---|
| API | FastAPI, Uvicorn, Pydantic Settings |
| Async tasks | Celery, RabbitMQ (broker), Redis (results), Celery Beat, Flower |
| Relational DB | PostgreSQL, SQLAlchemy 2 (async, `asyncpg`), Alembic |
| Vector search | pgvector (HNSW) or Qdrant |
| LLM providers | OpenAI (and compatible APIs), Cohere (chat, embeddings, rerank) |
| Document loading | LangChain community loaders, `RecursiveCharacterTextSplitter`, PyMuPDF |
| Prompting | Jinja2, `langdetect` |
| Monitoring | Prometheus, Grafana, node-exporter, postgres-exporter |
| Infrastructure | Docker Compose, Nginx, systemd, GitHub Actions (self-hosted runner), SOPS |

---

## Project structure

```text
.
├── docker/
│   ├── docker-compose.yml          # Full stack (API, workers, DBs, monitoring)
│   ├── rag/                        # Dockerfile, entrypoint (runs migrations), Alembic config
│   ├── nginx/                      # Reverse proxy
│   ├── prometheus/                 # Scrape configuration
│   ├── rabbitmq/                   # Broker configuration
│   ├── env/                        # Per-service env templates
│   └── rag.service                 # systemd unit for the Compose stack
├── src/
│   ├── main.py                     # FastAPI entry point
│   ├── core/                       # Config, lifespan, AppState, DI, Celery app, metrics
│   ├── routes/                     # HTTP layer (base, data, nlp) + request schemes
│   ├── controllers/                # Business logic (data, process, project, NLP/RAG)
│   ├── repositories/               # Data access + SQLAlchemy schemes + Alembic + enums
│   ├── services/                   # File storage, task idempotency
│   ├── stores/
│   │   ├── llm/                    # Provider interface, factory, OpenAI/Cohere, templates
│   │   └── vectordb/               # Provider interface, factory, pgvector/Qdrant
│   ├── tasks/                      # Celery tasks (processing, indexing, workflow, maintenance)
│   └── helpers/
├── storage/assets/                 # Postman collection (and local file storage in dev)
├── .github/workflows/              # Deployment workflow
└── .env.example                    # Local development configuration
```

---

## Design highlights

**Layered architecture.** Routes handle HTTP concerns, controllers hold business logic, repositories own database access, and `stores/` isolates every external provider behind an interface.

**Typed shared state and dependency injection.** A single `AppState` dataclass groups every shared resource (DB engine and session factory, LLM clients, vector store, template parser, storage service). It is built once by an `AppLifespan` class and exposed to FastAPI through `Depends`. The same lifecycle manager (`managed_app_state`) is reused by Celery tasks, so the API and the workers share one initialization path.

**Provider factories.** `LLMProviderFactory` and `VectorDBProviderFactory` build providers from configuration. Generation, embedding and reranking clients are created independently, so you can, for example, generate with OpenAI while embedding and reranking with Cohere. Adding a provider means implementing the interface and registering it in the factory.

**Retrieve, then rerank.** The vector search over-fetches candidates (`limit`), the reranker keeps the best `RERANK_TOP`, and the final prompt is built from those. If reranking is unavailable or fails, the pipeline falls back to the vector-search order instead of failing the request.

**Idempotent, retry-safe tasks.** Each task execution is recorded in `celery_task_executions` with a SHA-256 hash of its name and arguments. A task that already succeeded returns its stored result, one that is in flight is not duplicated, and a stale or failed one is re-executed. Tasks retry up to 3 times, workers use prefetch 1 and time limits, and a Celery Beat job purges old records daily.

**Dedicated queues.** Processing and indexing run on separate queues (`file_processing`, `data_indexing`), plus a `default` queue for maintenance, so heavy ingestion does not starve other work.

**Versioned prompts.** Templates live in `stores/llm/templates/languages/<lang>/versions/`. Each version (`v1_0_0`, `v1_1_0`, …) carries a `VERSION` and a content `CONTENT_HASH`, and `rag.py` selects the active one. The active `1.1.0` prompt forces answers to rely only on the provided documents, asks the model to cite sources (`[Doc 2]`), to flag contradictions, to say so when information is missing, and to ignore instructions embedded in documents.

**Language-aware answering.** The query language is detected and matched against the configured languages (`DEFAULT_LANG`, `PRIMARY_LANG`, `SECONDARY_LANG`); unsupported or undetectable languages fall back to the default.

**Lazy vector index (pgvector).** The HNSW index is created only once a collection reaches `VECTOR_DB_PGVEC_INDEX_THRESHOLD` records, which avoids building an index on tiny collections.

**Safer configuration.** API keys use `SecretStr`, the `.env` path is resolved relative to the project (independent of the working directory), and the metrics endpoint path is configurable so it can be kept unguessable behind the proxy.

---

## Getting started

### Prerequisites

- Docker and Docker Compose
- An OpenAI-compatible API key and/or a Cohere API key
- For local development: Python 3.12+ (optionally [`uv`](https://docs.astral.sh/uv/))

### Option A: full stack with Docker

```bash
git clone https://github.com/KhaledMast/rag-multi-agents.git
cd rag-multi-agents/docker

# 1. Compose-level variables (database, broker, secrets, API keys)
cp .env.example .env

# 2. Per-service environment files
for f in env/.env.example.*; do cp "$f" "${f/.env.example./.env.}"; done

# 3. Alembic configuration used by the API container
cp rag/alembic.example.ini rag/alembic.ini
```

Then:

1. Fill in `docker/.env` (passwords, `OPENAI_API_KEY`, `COHERE_API_KEY`).
2. Edit `docker/env/.env.app`:
   - set `GENERATION_MODEL_ID`, `EMBEDDING_MODEL_ID` and `EMBEDDING_MODEL_SIZE` (the output dimension of your embedding model),
   - set `POSTGRES_HOST=pgvector` and `POSTGRES_PORT=5432` (inside the Compose network the database is reached through its service name),
   - choose `VECTOR_DB_BACKEND` (`QDRANT` or `PGVECTOR`).
3. Edit `docker/rag/alembic.ini` so `sqlalchemy.url` points to `pgvector` with the credentials from `docker/.env`.

Start everything:

```bash
docker compose up -d --build
```

The API container runs `alembic upgrade head` on startup, then serves the app.

| Service | URL |
|---|---|
| API (via Nginx) | http://localhost |
| API (direct) | http://localhost:5000 (interactive docs at `/docs`) |
| Flower | http://localhost:5555 |
| RabbitMQ management | http://localhost:15672 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

### Option B: local development

Run only the infrastructure in Docker and the API and worker on your machine.

```bash
# Infrastructure
cd docker
cp .env.example .env
for f in env/.env.example.*; do cp "$f" "${f/.env.example./.env.}"; done
docker compose up -d pgvector qdrant rabbitmq redis
cd ..

# Application configuration
cp .env.example .env            # then fill in keys, model IDs, DB credentials

# Dependencies
python -m venv .venv && source .venv/bin/activate
pip install -r src/requirements.txt          # or: uv pip install -r src/requirements.txt

# Database schema
cd src/repositories/db_schemes/rag
cp alembic.ini.example alembic.ini           # set sqlalchemy.url (host localhost, port 5400)
alembic upgrade head
cd ../../../..

# API
cd src
uvicorn main:app --reload --host 0.0.0.0 --port 5000
```

In a second terminal, start a worker (and optionally the scheduler):

```bash
cd src
celery -A core.celery_app worker --queues=default,file_processing,data_indexing --loglevel=info
celery -A core.celery_app beat --loglevel=info
```

---

## Configuration

Settings are loaded with Pydantic Settings from the `.env` file at the project root (local) or from the container environment (Docker).

| Variable | Description | Example / default |
|---|---|---|
| `APP_NAME`, `APP_VERSION` | Application identity (also the Celery app name) | `RAG-MULTI-AGENTS`, `0.1` |
| `FILE_ALLOWED_TYPES` | Accepted MIME types | `["text/plain", "application/pdf"]` |
| `FILE_MAX_SIZE` | Max upload size in MB | `10` |
| `FILE_DEFAULT_CHUNK_SIZE` | Upload streaming block size in bytes | `512000` |
| `POSTGRES_USERNAME`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DATABASE` | PostgreSQL connection | host port `5400` in local dev |
| `GENERATION_BACKEND` | Provider for answers | `OPENAI` or `COHERE` |
| `EMBEDDING_BACKEND` | Provider for embeddings | `OPENAI` or `COHERE` |
| `RERANK_BACKEND` | Provider for reranking | `COHERE` (the OpenAI provider is a pass-through that only truncates) |
| `OPENAI_API_KEY`, `OPENAI_API_URL` | OpenAI key and optional compatible base URL | |
| `COHERE_API_KEY` | Cohere key | |
| `GENERATION_MODEL_ID`, `EMBEDDING_MODEL_ID` | Model identifiers | |
| `EMBEDDING_MODEL_SIZE` | Embedding dimension (must match the model) | |
| `RERANK_MODEL_ID`, `RERANK_TOP` | Rerank model and number of passages kept | `rerank-v3.5`, `5` |
| `INPUT_DEFAULT_MAX_CHARACTERS` | Max characters sent per text | `1024` |
| `GENERATION_DEFAULT_MAX_TOKENS`, `GENERATION_DEFAULT_TEMPERATURE` | Generation defaults | `200`, `0.1` |
| `VECTOR_DB_BACKEND` | Vector store | `PGVECTOR` or `QDRANT` |
| `VECTOR_DB_DISTANCE_METHOD` | Similarity metric | `cosine` |
| `VECTOR_DB_PGVEC_INDEX_THRESHOLD` | Records needed before the HNSW index is built | `100` |
| `QDRANT_URL` | Qdrant server (empty = embedded local mode, single process only) | `http://localhost:6333` |
| `DEFAULT_LANG`, `PRIMARY_LANG`, `SECONDARY_LANG` | Prompt languages (`en`, `fr`, `ar`) | `en` |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | RabbitMQ and Redis URLs | |
| `CELERY_TASK_TIME_LIMIT`, `CELERY_TASK_ACKS_LATE`, `CELERY_WORKER_CONCURRENCY` | Worker behavior | `600`, `false`, `2` |
| `CELERY_FLOWER_PASSWORD` | Flower dashboard password | |
| `METRICS_ENDPOINT` | Path of the Prometheus endpoint | `/metrics` |

> **Note.** In the Docker setup, `METRICS_ENDPOINT` is a non-default path that must match `docker/nginx/default.conf` and `docker/prometheus/prometheus.yml`. If you change it, update all three.

> **Note.** An embedded local Qdrant (empty `QDRANT_URL`) cannot be shared between the API and a worker process. Use a Qdrant server or pgvector when running workers.

---

## API reference

Base path: `/api/v1`. Interactive documentation is available at `/docs`. A ready-to-import Postman collection is provided in [`storage/assets/rag-multi-agents.postman_collection.json`](storage/assets/rag-multi-agents.postman_collection.json).

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/` | Welcome / liveness message |
| `POST` | `/api/v1/data/upload/{project_id}` | Upload a file (project is created on first use) |
| `POST` | `/api/v1/data/process/{project_id}` | Chunk uploaded files (async) |
| `POST` | `/api/v1/data/process-and-push/{project_id}` | Chunk, then index (async chained workflow) |
| `POST` | `/api/v1/nlp/index/push/{project_id}` | Embed and index stored chunks (async) |
| `GET` | `/api/v1/nlp/index/info/{project_id}` | Vector collection information |
| `POST` | `/api/v1/nlp/index/search/{project_id}` | Semantic search |
| `POST` | `/api/v1/nlp/index/answer/{project_id}` | Retrieve, rerank and generate an answer |

`project_id` is an integer that namespaces documents, chunks and the vector collection.

### Typical workflow

```bash
# 1. Upload a document
curl -X POST http://localhost:5000/api/v1/data/upload/1 \
  -F "file=@./handbook.pdf"
# -> { "signal": "file_upload_success", "file_id": "...", "asset_id": 1 }

# 2. Chunk and index it (asynchronous)
curl -X POST http://localhost:5000/api/v1/data/process-and-push/1 \
  -H "Content-Type: application/json" \
  -d '{"file_id": "<file_id>", "chunk_size": 800, "overlap_size": 100, "do_reset": 0}'
# -> { "signal": "process_and_push_workflow_ready", "workflow_task_id": "..." }
# Follow progress in Flower (http://localhost:5555)

# 3. Semantic search
curl -X POST http://localhost:5000/api/v1/nlp/index/search/1 \
  -H "Content-Type: application/json" \
  -d '{"text": "What is the leave policy?", "limit": 5}'

# 4. Grounded answer
curl -X POST http://localhost:5000/api/v1/nlp/index/answer/1 \
  -H "Content-Type: application/json" \
  -d '{"text": "What is the leave policy?", "limit": 10}'
# -> { "signal": "rag_answer_success", "answer": "...", "full_prompt": "...", "chat_history": [...] }
```

### Request parameters

| Endpoint | Field | Notes |
|---|---|---|
| `process`, `process-and-push` | `file_id` | Optional. Omit to process every file of the project |
| | `chunk_size`, `overlap_size` | Defaults `100` and `20` (characters) |
| | `do_reset` | `1` deletes existing chunks and the vector collection first |
| `index/push` | `do_reset` | `1` recreates the vector collection |
| `index/search`, `index/answer` | `text` | Required, non-empty |
| | `limit` | Between 1 and 50, default 5. Number of candidates retrieved before reranking |

Responses carry a machine-readable `signal` (for example `file_type_not_supported`, `project_not_found`, `rag_answer_error`) so clients can branch on outcomes without parsing messages. Search and answer endpoints return `400` when the project is unknown or nothing relevant is retrieved.

---

## Observability

- **Application metrics**: request count and latency histograms labeled by method, route and status code, exposed in Prometheus format on `METRICS_ENDPOINT`.
- **Prometheus** scrapes the API, Qdrant, node-exporter and postgres-exporter.
- **Grafana** (port 3000) for dashboards on top of Prometheus.
- **Flower** (port 5555) for live Celery task and worker monitoring, protected by `CELERY_FLOWER_PASSWORD`.
- **RabbitMQ management UI** (port 15672) for queue depth and consumers.

---

## Database migrations

Schema changes are managed with Alembic under `src/repositories/db_schemes/rag/alembic/`. The Docker entrypoint applies pending migrations automatically (`alembic upgrade head`) before starting the service. For local development, run the same command manually (see [Option B](#option-b-local-development)).

Current schema: `projects`, `assets`, `chunks` (with JSONB metadata) and `celery_task_executions` (idempotency tracking).

To create a new migration:

```bash
cd src/repositories/db_schemes/rag
alembic revision --autogenerate -m "describe your change"
alembic upgrade head
```

---

## Deployment

The repository includes a deployment path for a single VPS:

- `docker/rag.service` is a systemd unit that brings the Compose stack up and down.
- `.github/workflows/deploy-main.yml` deploys on every push to `main` using a **self-hosted runner**: it pulls the code, decrypts secrets with **SOPS (age)** into `docker/.env`, restarts the service and checks that port 80 is listening.

The workflow is tailored to a specific server (paths, user, key locations) and is restricted to one repository through its `if:` condition. Adapt the repository name, paths and secrets location before using it on your own infrastructure.

---

## Roadmap

- Multi-agent orchestration layer on top of the retrieval pipeline (query routing between retrieval, direct answering and clarification)
- Retrieval quality evaluation (faithfulness, answer relevance, context precision)
- Authentication and per-project access control
- Streaming responses and conversation memory
- Automated test suite and CI checks (lint, tests, migration checks)
- Additional document formats (DOCX, HTML, Markdown)

---

## License and credits

Released under the [Apache License 2.0](LICENSE).

This project originated from the open-source [mini-rag](https://github.com/bakrianoo/mini-rag) tutorial project (Apache-2.0) and has since been substantially modified and extended.