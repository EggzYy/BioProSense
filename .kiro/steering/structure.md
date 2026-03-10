# Project Structure

```
src/
├── main.py                          # FastAPI app, lifespan, middleware, exception handlers
├── api/v1/bioprocess.py             # REST endpoints (batch CRUD, analytics, SPC, correlation)
├── core/                            # Cross-cutting infrastructure
│   ├── config.py                    # Pydantic Settings (env-based config, fail-fast)
│   ├── database.py                  # Async SQLAlchemy engine + session factory
│   ├── auth.py                      # JWT authentication (HS256)
│   ├── audit.py                     # GMP audit logging
│   ├── cache.py                     # Redis caching
│   ├── rate_limit.py                # Rate limiting
│   ├── resilience.py                # Retry / circuit breaker patterns
│   └── mlflow_config.py             # MLflow experiment setup
├── models/bioprocess.py             # SQLAlchemy ORM (Batch, ProcessData, AuditLog)
├── schemas/                         # Pydantic request/response models
│   ├── bioprocess.py                # Batch, SPC, MVA, correlation schemas
│   └── predictive_models.py         # ML prediction schemas
├── modules/bioprocess/              # Domain module (vertical slice)
│   ├── analytics/                   # SPC, batch analysis, correlation, timeseries, caching
│   │   ├── batch_analyzer.py
│   │   ├── spc.py
│   │   ├── correlation.py
│   │   ├── timeseries_utils.py
│   │   ├── cache_strategy.py
│   │   ├── parallel.py
│   │   ├── data_streaming.py
│   │   └── exceptions.py           # Domain-specific exception hierarchy
│   ├── ingestion/                   # Data ingestion adapters
│   │   ├── kafka_consumer.py
│   │   ├── kafka_producer.py
│   │   ├── lims_client.py
│   │   └── opcua_client.py
│   ├── models/                      # ML predictive models
│   │   ├── router.py               # Prediction + monitoring endpoints
│   │   ├── titer_predictor.py
│   │   ├── viability_trajectory.py
│   │   ├── impurity_classifier.py
│   │   ├── downstream_yield.py
│   │   ├── feature_engineering.py
│   │   ├── model_monitor.py
│   │   ├── optuna_tuning.py
│   │   ├── train_*.py              # Training pipelines
│   │   ├── configs/                 # Model hyperparameter configs
│   │   └── utils/                   # Prediction rate limiting, model utils, etc.
│   └── reporting/                   # PDF/report generation (stub)
└── migrations/                      # SQL migration scripts

tests/
├── conftest.py                      # Shared fixtures (client, auth, sample data)
├── unit/                            # No external deps, mocked DB/services
├── integration/                     # Requires docker compose services
├── property/                        # Hypothesis property-based tests
└── performance/                     # Performance benchmarks

migrations/                          # Alembic migration versions
docker/                              # Dockerfile + docker-compose.yml
airflow/dags/                        # Airflow DAG definitions
```

## Conventions
- API responses use a standard envelope: `{"success": bool, "data": ..., "error": ...}`
- Domain exceptions are defined in `analytics/exceptions.py` and mapped to HTTP status codes in `main.py`
- Pydantic schemas use `@field_validator` for input validation with descriptive error messages
- Config is loaded from env vars via pydantic-settings (`Settings` class, `.env` file)
- All datetime values are timezone-aware (UTC)
- Test files mirror source structure: `test_<module_name>.py`
- Property tests live in `tests/property/` with dedicated conftest
