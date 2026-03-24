#!/bin/bash
# Create a separate database for MLflow so its Alembic migrations
# don't collide with the application's alembic_version table.
# This script runs automatically on first Postgres container init.
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE DATABASE mlflow_db OWNER $POSTGRES_USER;
EOSQL
