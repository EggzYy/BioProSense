# Tech Stack & Build System

## Language & Runtime

- Python 3.12+ (see `.python-version`)
- Package manager: `uv` (lockfile: `uv.lock`)
- Legacy: `poetry.lock` and `pyproject_old.toml` exist but `uv` is the active tool

## Core Frameworks (Backend)

- FastAPI (async REST API framework)
- Pydantic v2 + pydantic-settings (validation, config)
- SQLAlchemy 2.x (async ORM with `asyncpg` driver)
- Alembic (database migrations)

## Frontend

- React 19 + TypeScript
- Vite (build tool + dev server)
- MUI (Material UI) component library
- React Router DOM (routing)
- Redux Toolkit + Zustand (state management)
- TanStack React Query (server state / data fetching)
- Axios (HTTP client)
- Recharts (charting)
- Zod (runtime validation)
- MSW (Mock Service Worker for API mocking in tests)
- Vitest + @testing-library/react (unit testing)
- Playwright (E2E testing)
- ESLint + typescript-eslint (linting)

## Data & ML

- pandas, polars, numpy, scipy (data processing)
- scikit-learn, XGBoost, LightGBM (ML models)
- PyTorch (deep learning, viability trajectory)
- SHAP (model explainability)
- Optuna (hyperparameter tuning)
- MLflow (experiment tracking, model registry)

## Infrastructure Services

- PostgreSQL 15 + TimescaleDB (time-series database)
- Redis (caching, rate limiting)
- Apache Kafka (sensor data streaming)
- OPC-UA (industrial sensor protocol)
- Docker Compose for local dev (`docker/docker-compose.yml`)

## Auth & Security

- JWT (python-jose) with OAuth2 password bearer
- bcrypt password hashing (passlib)
- Role-based access control (RBAC)

## Testing (Backend)

- pytest with pytest-asyncio, pytest-cov, pytest-mock, pytest-timeout
- Hypothesis (property-based testing)
- Test categories via markers: `unit`, `integration`, `property`, `slow`, `asyncio`
- Coverage target: 80% (currently relaxed during development)

## Testing (Frontend)

- Vitest with jsdom environment
- @testing-library/react + @testing-library/user-event
- fast-check (property-based testing)
- Playwright (E2E)
- MSW for API mocking

## Linting & Formatting

- Ruff (Python linter + formatter, v0.15.5)
- ESLint (frontend linting)

## Common Commands

```bash
# Install backend dependencies
uv sync

# Install frontend dependencies
cd frontend && npm install

# Run all backend tests with coverage
uv run pytest

# Run specific backend test categories
uv run pytest -m unit
uv run pytest -m integration
uv run pytest -m property

# Run a single backend test file
uv run pytest tests/unit/test_auth.py -v

# Run frontend tests
cd frontend && npx vitest --run

# Lint backend
uv run ruff check src/ tests/
uv run ruff format src/ tests/

# Lint frontend
cd frontend && npx eslint .

# Type checking (backend)
uv run mypy src/

# Start infrastructure services
docker compose -f docker/docker-compose.yml up -d

# Run database migrations
uv run alembic upgrade head

# Start the backend dev server
uv run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

# Start the frontend dev server
cd frontend && npm run dev
```

## Environment Configuration

- Copy `.env.template` to `.env` and fill in values
- Settings loaded via pydantic-settings from env vars / `.env` file
- Config class: `src/core/config.py` → `Settings`
- Frontend env: `frontend/.env.template`
