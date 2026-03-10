# Tech Stack & Build

## Language & Runtime
- Python 3.11+
- Package manager: Poetry (`pyproject.toml`)
- Virtual env: `.venv/`

## Frameworks & Libraries
- Web: FastAPI + Uvicorn
- Validation: Pydantic v2 + pydantic-settings
- ORM: SQLAlchemy 2.0 (async, asyncpg driver)
- Migrations: Alembic
- Database: TimescaleDB (PostgreSQL 15 with hypertables), qdrant
- Cache: Redis
- Messaging: Kafka (kafka-python)
- ML: scikit-learn, XGBoost, PyTorch, Optuna (hyperparameter tuning), SHAP (explainability)
- ML tracking: MLflow
- Data: pandas, polars, NumPy, SciPy
- Auth: python-jose (JWT HS256), passlib (bcrypt)
- Industrial: asyncua (OPC-UA client)
- Reporting: ReportLab, Plotly
- HTTP client: httpx

## Linting & Type Checking
- Linter: Ruff (line-length 120, rules: E, F, W, I, N, UP, B, A, SIM)
- Type checker: mypy (strict mode, pydantic plugin)

## Testing
- Framework: pytest with pytest-asyncio (auto mode)
- Property-based testing: Hypothesis
- Coverage: pytest-cov (source: `src/`)
- Mocking: pytest-mock
- Test markers: `unit`, `integration`, `property`, `slow`, `asyncio`

## Infrastructure (Docker Compose)
- TimescaleDB 2.13 (pg15)
- Redis 7.2
- Kafka (Confluent 7.5.3) + Zookeeper
- MLflow 2.9.2

## Common Commands
```bash
# Install dependencies
poetry install

# Run all tests with coverage
poetry run pytest

# Run only unit tests
poetry run pytest tests/unit/

# Run property-based tests
poetry run pytest tests/property/

# Run integration tests (requires docker compose up)
poetry run pytest tests/integration/ -m integration

# Lint
poetry run ruff check src/ tests/

# Type check
poetry run mypy src/

# Start dev server
poetry run uvicorn src.main:app --reload --port 8000

# Start infrastructure
docker compose -f docker/docker-compose.yml up -d

# Run migrations
poetry run alembic upgrade head
```
