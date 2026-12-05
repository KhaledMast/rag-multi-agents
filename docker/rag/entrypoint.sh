#!/bin/bash
set -e

echo "Running database migrations..."
cd /app/repositories/db_schemes/rag/
alembic upgrade head
cd /app

exec "$@"
