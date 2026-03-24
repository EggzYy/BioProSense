# Project Structure

```
src/
├── main.py                          # FastAPI app entrypoint, middleware, exception handlers
├── api/v1/                          # Versioned REST API endpoints
│   ├── auth.py                      # Authentication endpoints
│   ├── bioprocess.py                # Batch analytics, predictions, SPC, correlation endpoints
│   ├── reports.py                   # Report generation, signatures, downloads
│   └── synthetic.py                 # Synthetic data generation API
├── core/                            # Cross-cutting infrastructure
│   ├── config.py                    # pydantic-settings configuration
│   ├── auth.py                      # JWT auth, RBAC (roles: reader, analyst, approver, admin)
│   ├── audit.py                     # Audit trail logging
│   ├── cache.py                     # Redis caching
│   ├── database.py                  # SQLAlchemy async engine/session
│   ├── mlflow_config.py             # MLflow experiment tracking setup
│   ├── rate_limit.py                # Request rate limiting
│   └── resilience.py                # Retry/circuit-breaker patterns
├── models/                          # SQLAlchemy ORM models
│   ├── bioprocess.py                # Batch, sensor reading tables
│   └── reporting.py                 # Report, signature tables
├── schemas/                         # Pydantic request/response schemas
│   ├── bioprocess.py                # Batch, sensor, prediction schemas
│   ├── predictive_models.py         # ML prediction schemas
│   ├── reporting.py                 # Report schemas
│   └── synthetic.py                 # Synthetic data schemas
└── modules/
    └── bioprocess/                  # Module 1: Bioprocess Data Analytics Engine
        ├── analytics/               # Batch analysis, SPC, correlation, time-series
        │   ├── batch_analyzer.py    # Batch comparison, golden batch, deviation scoring
        │   ├── cache_strategy.py    # Analytics result caching
        │   ├── correlation.py       # Parameter correlation analysis
        │   ├── data_streaming.py    # WebSocket real-time streaming
        │   ├── exceptions.py        # Domain-specific exception classes
        │   ├── parallel.py          # Parallel processing utilities
        │   ├── spc.py               # Statistical process control charts
        │   └── timeseries_utils.py  # Time-series alignment, DTW
        ├── ingestion/               # External data source connectors
        │   ├── kafka_consumer.py    # Kafka sensor data consumer
        │   ├── kafka_producer.py    # Kafka event producer
        │   ├── lims_client.py       # LIMS API integration
        │   └── opcua_client.py      # OPC-UA sensor protocol client
        ├── models/                  # ML predictive models
        │   ├── router.py            # Prediction + monitoring API routes
        │   ├── titer_predictor.py   # XGBoost titer forecasting
        │   ├── impurity_classifier.py # Random Forest impurity classification
        │   ├── viability_trajectory.py # LSTM viability prediction
        │   ├── downstream_yield.py  # Gradient boosting yield prediction
        │   ├── feature_engineering.py # Feature extraction pipeline
        │   ├── model_monitor.py     # PSI drift detection
        │   ├── optuna_tuning.py     # Hyperparameter optimization
        │   ├── train_*.py           # Training scripts per model
        │   └── utils/               # Input validation, rate limiting, metrics
        ├── reporting/               # GMP-compliant report generation
        │   ├── batch_report.py      # PDF batch report builder
        │   ├── chart_exporter.py    # Plotly chart export
        │   ├── data_integrity.py    # SHA-256 checksum verification
        │   ├── event_listener.py    # Report event hooks
        │   ├── monthly_dashboard.py # Monthly performance reports
        │   ├── orchestrator.py      # Report workflow orchestration
        │   ├── signature_service.py # Electronic signature (21 CFR Part 11)
        │   └── weekly_trend.py      # Weekly trend summaries
        └── synthetic/               # Synthetic data generation engine
            ├── exceptions.py        # Synthetic-specific exceptions
            ├── generator.py         # Core synthetic batch data generator
            ├── lims.py              # Synthetic LIMS data generation
            ├── models.py            # Synthetic data domain models
            ├── persistence.py       # Synthetic data DB persistence
            ├── scenarios.py         # Scenario engine (normal, stress, fault)
            ├── statistical.py       # Statistical validation of generated data
            ├── streaming.py         # Synthetic real-time streaming
            └── timeseries.py        # Time-series generation utilities

frontend/
├── index.html                       # Vite entry HTML
├── vite.config.ts                   # Vite build configuration
├── vitest.config.ts                 # Vitest test configuration
├── eslint.config.js                 # ESLint configuration
├── tsconfig.json                    # TypeScript config
├── package.json                     # npm dependencies
└── src/
    ├── main.tsx                     # React app entrypoint
    ├── App.tsx                      # Root app component with routing
    ├── core/
    │   ├── api/
    │   │   ├── client.ts            # Axios API client with interceptors
    │   │   ├── errorHandler.ts      # Centralized API error handling
    │   │   ├── websocket.ts         # WebSocket connection manager
    │   │   └── endpoints/           # Typed API endpoint functions
    │   ├── auth/
    │   │   ├── AuthContext.tsx       # React auth context provider
    │   │   ├── AuthGuard.tsx        # Route protection component
    │   │   ├── LoginPage.tsx        # Login page
    │   │   └── useAuth.ts           # Auth hook
    │   ├── routing/
    │   │   ├── ModuleRegistry.ts    # Dynamic module registration
    │   │   └── routes.tsx           # Route definitions
    │   └── theme/
    │       └── theme.ts             # MUI theme customization
    ├── layout/
    │   ├── AppShell.tsx             # Main layout wrapper
    │   ├── Header.tsx               # Top navigation bar
    │   ├── ModuleNav.tsx            # Module navigation
    │   └── Sidebar.tsx              # Side navigation drawer
    ├── modules/
    │   └── module1/                 # Module 1 UI (scaffold)
    │       ├── components/          # Module-specific components
    │       ├── hooks/               # Module-specific hooks
    │       └── pages/               # Module page components
    ├── shared/
    │   ├── components/              # Reusable UI components
    │   │   ├── Chart/               # Chart wrapper component
    │   │   ├── DataTable/           # Data table with sorting/pagination
    │   │   ├── ErrorAlert/          # Error display component
    │   │   ├── ErrorBoundary/       # React error boundary
    │   │   ├── FormField/           # Form field wrapper
    │   │   └── LoadingSpinner/      # Loading indicator
    │   ├── hooks/                   # Shared custom hooks
    │   │   ├── useDebounce.ts       # Debounce hook
    │   │   ├── useLocalStorage.ts   # Local storage hook
    │   │   ├── usePagination.ts     # Pagination hook
    │   │   └── usePermissions.ts    # RBAC permissions hook
    │   └── utils/                   # Shared utilities
    │       ├── formatters.ts        # Data formatting helpers
    │       └── validators.ts        # Input validation helpers
    └── types/                       # Shared TypeScript types
        ├── index.ts                 # Common type exports
        ├── batch.ts                 # Batch-related types
        └── synthetic.ts             # Synthetic data types

tests/                               # Backend tests
├── conftest.py                      # Shared fixtures (client, auth, sample data)
├── unit/                            # Fast, no external deps
├── integration/                     # Require docker compose services
├── property/                        # Hypothesis property-based tests
└── performance/                     # Load/perf benchmarks

frontend/tests/                      # Frontend tests
├── unit/                            # Vitest unit tests
├── integration/                     # Integration tests
└── e2e/                             # Playwright E2E tests

docker/
├── docker-compose.yml               # Local dev services (Postgres, Redis, Kafka, MLflow)
└── Dockerfile

migrations/                          # Alembic DB migrations
airflow/dags/                        # Airflow DAG definitions
```

## Key Conventions

- API routes are versioned under `src/api/v1/`
- All API responses use a standard envelope: `{"success": bool, "data": ..., "error": ...}`
- Domain exceptions live in `src/modules/bioprocess/analytics/exceptions.py` and are mapped to HTTP status codes via centralized handlers in `main.py`
- Pydantic schemas go in `src/schemas/`, ORM models in `src/models/`
- Business logic lives in `src/modules/` organized by domain module
- Backend test files mirror source structure with `test_` prefix
- Frontend follows feature-based module structure under `src/modules/`
- Shared frontend components, hooks, and utils live under `src/shared/`
- Frontend types are centralized in `src/types/`
