APP_NAME="RAG-MULTI-AGENTS"
APP_VERSION="0.1"


FILE_ALLOWED_TYPES=["text/plain", "application/pdf"]
FILE_MAX_SIZE=10
FILE_DEFAULT_CHUNK_SIZE=512000 # 512KB

# MONGODB_URL=""
# MONGODB_DATABASE=""

# POSTGRES_USERNAME=""
# POSTGRES_PASSWORD=""
POSTGRES_HOST="localhost"
POSTGRES_PORT=5432
# POSTGRES_DATABASE=""

# ========================= LLM Config =========================
GENERATION_BACKEND = "OPENAI"
EMBEDDING_BACKEND = "COHERE"
RERANK_BACKEND="COHERE"

# OPENAI_API_KEY=""
OPENAI_API_URL=""
COHERE_API_KEY=""

GENERATION_MODEL_ID=""
EMBEDDING_MODEL_ID=""
EMBEDDING_MODEL_SIZE=
RERANK_MODEL_ID="rerank-v3.5"
RERANK_TOP=5

INPUT_DEFAULT_MAX_CHARACTERS=1024
GENERATION_DEFAULT_MAX_TOKENS=200
GENERATION_DEFAULT_TEMPERATURE=0.1

# ========================= Vector DB Config =========================
VECTOR_DB_BACKEND_LITERAL = ["QDRANT", "PGVECTOR"]
VECTOR_DB_BACKEND="QDRANT"
VECTOR_DB_PATH="qdrant_db"
VECTOR_DB_DISTANCE_METHOD="cosine"
VECTOR_DB_PGVEC_INDEX_THRESHOLD = 100
# Qdrant server URL (used when VECTOR_DB_BACKEND="QDRANT")
# Docker: API and worker reach the container by its service name
QDRANT_URL="http://qdrant:6333"
# Local run (API on your machine, Qdrant container published on localhost):
# QDRANT_URL="http://localhost:6333"
# Empty = embedded local Qdrant (single process only, do not share between API and worker):
# QDRANT_URL=""

# ========================= Template Configs =========================
DEFAULT_LANG="en"
PRIMARY_LANG="en"
SECONDARY_LANG="en"

# CELERY_BROKER_URL="amqp://rag_user:rag_rabbitmq@rabbitmq:5672/rag_vhost"
# CELERY_RESULT_BACKEND="redis://:password_redis@redis:6379/0"
CELERY_TASK_SERIALIZER="json"
CELERY_TASK_TIME_LIMIT=600
CELERY_TASK_ACKS_LATE=false
CELERY_WORKER_CONCURRENCY=2
# CELERY_FLOWER_PASSWORD="rag_flower"

METRICS_ENDPOINT="/metrics_9f8a7b6c5d4e3f2a1b0c9d8e"
STORAGE_BASE_PATH="/app"
