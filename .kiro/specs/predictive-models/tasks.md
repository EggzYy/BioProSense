# Implementation Plan: Predictive Models Module (M1.3)

## Overview

Implement the ML-based quality prediction module for BioproSense, building on existing M1.0 (Foundation), M1.1 (Data Ingestion), and M1.2 (Batch Analytics) infrastructure. The implementation follows a bottom-up approach: data models and schemas first, then feature engineering, individual prediction models, training pipelines with Optuna, model monitoring/drift detection, audit logging, and finally API endpoint wiring. All code lives under `src/modules/bioprocess/models/` with tests in `tests/`.

## Tasks

- [ ] 1. Set up module structure, schemas, and utility foundations
  - [ ] 1.1 Create the `src/modules/bioprocess/models/` package with `__init__.py`, `configs/` directory with YAML config files (titer_predictor.yaml, impurity_classifier.yaml, viability_trajectory.yaml, downstream_yield.yaml), and `utils/` package
    - Create `__init__.py` that exports all model classes
    - Create default hyperparameter YAML configs per the design document
    - _Requirements: 8.1, 8.4_

  - [ ] 1.2 Define Pydantic schemas and dataclasses for FeatureVector, PredictionResult, and ModelConfig in `src/schemas/predictive_models.py`
    - FeatureVector: batch_id (pattern `[A-Z]{3}-\d{4}-\d{3}`), prediction_day (1-14), features dict, feature_names list, timestamp
    - PredictionResult: model_name, model_version (semver), batch_id, prediction_day, prediction, confidence_interval (lower < upper), feature_importances, timestamp
    - ModelConfig: model_name, model_type, hyperparameters, feature_names, training_date, performance_metrics, mlflow_run_id, mlflow_model_uri
    - Add InsufficientDataError custom exception class
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6_

  - [ ] 1.3 Write unit tests for schema validation
    - Test batch_id pattern validation accepts/rejects correctly
    - Test up_to_day range validation
    - Test confidence_interval lower < upper constraint
    - Test model_version semver format validation
    - Test FeatureVector finiteness validation rejects NaN/inf
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

  - [ ] 1.4 Create `src/modules/bioprocess/models/utils/feature_utils.py` with helper functions for rolling statistics, slope computation (linear regression), AUC (trapezoidal integration), coefficient of variation, and delta calculations
    - _Requirements: 1.1_

  - [ ] 1.5 Create `src/modules/bioprocess/models/utils/model_utils.py` with MLflow model loading helper (with exponential backoff retry and in-memory caching), and `utils/metrics.py` with PSI calculation helper
    - Model loader: retry 3 times at 1s, 2s, 4s intervals; fall back to cached version on failure
    - _Requirements: 9.1, 9.2_

  - [ ] 1.6 Write unit tests for utility functions
    - Test rolling statistics computation correctness
    - Test slope calculation with known linear data
    - Test AUC with known geometric shapes
    - Test PSI calculation with identical distributions (PSI=0) and shifted distributions (PSI>0)
    - _Requirements: 1.1, 6.2, 6.3_

- [ ] 2. Implement FeatureEngineer
  - [ ] 2.1 Implement `src/modules/bioprocess/models/feature_engineering.py` with the FeatureEngineer class
    - Constructor takes AsyncSession and optional Redis cache
    - `engineer_features(batch_id, up_to_day, parameters)` method: queries process_data from TimescaleDB for days 0 through up_to_day, computes rolling stats (mean, std, min, max, range), slope, AUC, CV, and delta features per parameter per day
    - Validate batch_id matches `[A-Z]{3}-\d{4}-\d{3}` pattern
    - Validate up_to_day is integer in [1, 14]
    - Apply forward-fill for missing data points
    - Raise InsufficientDataError if fewer than 10 data points for any parameter
    - Validate all computed features are finite (no NaN, inf)
    - Produce exactly (num_parameters × 7 × up_to_day) features with naming pattern `{param}_{stat}_day{N}`
    - Cache FeatureVector in Redis with key `features:{batch_id}:{up_to_day}` and 1-hour TTL
    - Return cached result on cache hit without recomputing
    - Retry TimescaleDB connection with exponential backoff (3 attempts) on failure, return HTTP 503 if all fail
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 7.1, 7.2, 9.2_

  - [ ] 2.2 Write property test: Feature Count Invariant
    - **Property 1: Feature Count Invariant**
    - For any valid up_to_day in [1, 14] and parameter list, verify feature count equals (num_parameters × 7 × up_to_day) and all feature names follow `{param}_{stat}_day{N}` pattern
    - **Validates: Requirements 1.1, 1.2**

  - [ ] 2.3 Write property test: Feature Finiteness
    - **Property 2: Feature Finiteness**
    - For any valid input, verify all computed feature values are finite (not NaN, not inf, not -inf)
    - **Validates: Requirements 1.3, 7.3**

  - [ ] 2.4 Write property test: Feature Cache Consistency
    - **Property 3: Feature Cache Consistency**
    - For any batch_id and up_to_day, calling engineer_features twice within TTL returns identical values and second call is served from cache
    - **Validates: Requirements 1.4, 1.5, 1.8**

  - [ ] 2.5 Write property test: Input Validation Consistency
    - **Property 12: Input Validation Consistency**
    - For any string, FeatureEngineer accepts batch_id iff it matches `[A-Z]{3}-\d{4}-\d{3}`, and accepts up_to_day iff it is integer in [1, 14]
    - **Validates: Requirements 7.1, 7.2**

  - [ ] 2.6 Write unit tests for FeatureEngineer
    - Test feature computation with synthetic time-series data
    - Test forward-fill behavior for missing data
    - Test cache hit/miss with mocked Redis
    - Test InsufficientDataError raised when < 10 data points
    - Test DB retry with exponential backoff on connection failure
    - _Requirements: 1.1, 1.3, 1.4, 1.6, 1.7, 9.2_

- [ ] 3. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 4. Implement TiterPredictor
  - [ ] 4.1 Implement `src/modules/bioprocess/models/titer_predictor.py` with the TiterPredictor class
    - Constructor loads XGBoost model from MLflow Registry URI `models:/TiterPredictor/Production` with retry/fallback via model_utils
    - `predict(features, return_confidence=True)` method: validates input features match training schema, rejects non-finite values, performs XGBoost inference
    - Compute 90% prediction interval using quantile regression (0.05, 0.95 quantiles)
    - Compute SHAP feature importances, return top 10 sorted by absolute SHAP value
    - Constrain predictions to [0.0, 20.0] g/L range; clip out-of-range values, flag as "clipped" in metadata, log warning to MLflow
    - Cache model in memory, reload only when new version promoted to Production in MLflow Registry
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 9.1, 9.3_

  - [ ] 4.2 Write property test: Titer Prediction Bounds
    - **Property 4: Titer Prediction Bounds**
    - For any valid FeatureVector, predicted_titer_g_l is in range [0.0, 20.0]
    - **Validates: Requirements 2.2, 9.3**

  - [ ] 4.3 Write property test: Confidence Interval Ordering
    - **Property 5: Confidence Interval Ordering**
    - For any prediction with confidence interval, lower bound is strictly less than upper bound
    - **Validates: Requirements 2.3, 5.2, 7.5**

  - [ ] 4.4 Write property test: SHAP Feature Importances Structure
    - **Property 6: SHAP Feature Importances Structure**
    - For any valid prediction, feature_importances contains exactly 10 entries sorted by descending absolute SHAP value
    - **Validates: Requirement 2.4**

  - [ ] 4.5 Write unit tests for TiterPredictor
    - Test prediction with valid features returns expected schema
    - Test prediction clipping for out-of-range values and "clipped" flag
    - Test rejection of non-finite input features
    - Test feature schema mismatch error
    - Test model loading retry and fallback behavior
    - _Requirements: 2.1, 2.2, 2.5, 2.6, 2.8, 9.1, 9.3_

- [ ] 5. Implement ImpurityClassifier
  - [ ] 5.1 Implement `src/modules/bioprocess/models/impurity_classifier.py` with the ImpurityClassifier class
    - Constructor loads 3 separate Random Forest models from MLflow Registry (HCP, aggregates, charge variants)
    - `classify(features)` method: predicts HCP (ppm), aggregates (%), charge variants (%) using separate models
    - Apply acceptance thresholds: classify as "accept" iff HCP < 100 ppm AND aggregates < 5% AND charge variants < 10%
    - Return confidence score for classification decision
    - Log each classification to audit_log with batch_id, predicted values, result, timestamp
    - Cache models in memory for application lifecycle
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

  - [ ] 5.2 Write property test: Impurity Classification Threshold Consistency
    - **Property 7: Impurity Classification Threshold Consistency**
    - For any predicted impurity values, classify as "accept" iff HCP < 100 AND aggregates < 5% AND charge_variants < 10%, confidence in [0.0, 1.0]
    - **Validates: Requirements 3.2, 3.3**

  - [ ] 5.3 Write unit tests for ImpurityClassifier
    - Test classification with values clearly in accept range
    - Test classification with values clearly in reject range
    - Test boundary values (HCP=100, aggregates=5, charge_variants=10)
    - Test audit log entry creation
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

- [ ] 6. Implement ViabilityTrajectoryModel
  - [ ] 6.1 Implement `src/modules/bioprocess/models/viability_trajectory.py` with the ViabilityTrajectoryModel class
    - Constructor loads PyTorch LSTM model from MLflow Registry
    - `forecast(batch_id, current_day, forecast_hours)` method: queries last 24h of VCD, glucose, lactate, viability data
    - Normalize input sequences using stored scaler from MLflow training run
    - Generate hourly viability predictions using sliding window LSTM inference
    - Denormalize outputs before returning
    - Constrain all viability predictions to [0.0, 100.0]%
    - Set alert_triggered=True and record alert_time if any predicted viability < 80%
    - Set alert_triggered=False and alert_time=None if all predictions >= 80%
    - Return forecast list with length equal to forecast_hours
    - Raise InsufficientDataError if fewer than 24 hours of historical data
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7_

  - [ ] 6.2 Write property test: Viability Forecast Structure and Bounds
    - **Property 8: Viability Forecast Structure and Bounds**
    - For any valid forecast_hours in [1, 48], forecast list length equals forecast_hours and all viability_pct in [0.0, 100.0]
    - **Validates: Requirements 4.2, 4.3**

  - [ ] 6.3 Write property test: Viability Alert Consistency
    - **Property 9: Viability Alert Consistency**
    - alert_triggered is True iff at least one viability_pct < 80.0, and alert_time equals timestamp of first such prediction
    - **Validates: Requirements 4.4, 4.5**

  - [ ] 6.4 Write unit tests for ViabilityTrajectoryModel
    - Test LSTM forward pass with synthetic sequences
    - Test normalization/denormalization round-trip
    - Test alert triggering with declining viability data
    - Test no alert with stable viability data
    - Test InsufficientDataError with < 24h of data
    - _Requirements: 4.1, 4.2, 4.4, 4.5, 4.7_

- [ ] 7. Implement DownstreamYieldModel
  - [ ] 7.1 Implement `src/modules/bioprocess/models/downstream_yield.py` with the DownstreamYieldModel class
    - Constructor loads LightGBM model from MLflow Registry
    - `predict_yield(features)` method: predicts chromatography yield percentage
    - Compute 90% confidence interval with lower < upper
    - Classify risk_level: "low" (yield > 85%), "medium" (70% ≤ yield ≤ 85%), "high" (yield < 70%)
    - Log predictions to audit_log
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

  - [ ] 7.2 Write property test: Downstream Yield Risk Classification
    - **Property 10: Downstream Yield Risk Classification**
    - For any predicted yield, risk_level is "low" when yield > 85%, "medium" when 70% ≤ yield ≤ 85%, "high" when yield < 70%
    - **Validates: Requirement 5.3**

  - [ ] 7.3 Write unit tests for DownstreamYieldModel
    - Test prediction with valid features
    - Test risk classification at boundary values (70%, 85%)
    - Test confidence interval ordering
    - Test audit log entry creation
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

- [ ] 8. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 9. Implement ModelMonitor and drift detection
  - [ ] 9.1 Implement `src/modules/bioprocess/models/model_monitor.py` with the ModelMonitor class
    - Constructor takes AsyncSession and MlflowClient
    - `log_prediction(model_name, features, prediction, batch_id)` method: logs prediction features, result, batch_id, timestamp to model_predictions table
    - `calculate_psi(model_name, window_days)` method: loads training distribution from MLflow, queries production predictions for window, computes PSI per feature using 10-bin histogram comparison, aggregates as weighted average by feature importance
    - Return non-negative PSI score
    - Log PSI to MLflow as metric `{model_name}_psi`
    - Trigger Celery retraining task and notification when PSI >= 0.2
    - Raise InsufficientDataError if fewer than 100 production predictions in window
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7_

  - [ ] 9.2 Write property test: PSI Non-Negativity
    - **Property 11: PSI Non-Negativity**
    - For any model_name and window_days in [7, 90], PSI score is non-negative, computed as weighted average by feature importance
    - **Validates: Requirements 6.3, 6.7**

  - [ ] 9.3 Write unit tests for ModelMonitor
    - Test PSI=0 for identical distributions
    - Test PSI>0.2 for significantly shifted distributions triggers retraining
    - Test prediction logging to model_predictions table
    - Test InsufficientDataError when < 100 predictions
    - Test PSI metric logged to MLflow
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.6_

- [ ] 10. Implement training pipelines with Optuna hyperparameter tuning
  - [ ] 10.1 Implement `src/modules/bioprocess/models/optuna_tuning.py` with generic Optuna objective wrapper and trial logging to MLflow
    - Log each trial's parameters and objective value to MLflow
    - _Requirements: 8.4_

  - [ ] 10.2 Implement `src/modules/bioprocess/models/train_titer.py` training script
    - Load training data from TimescaleDB, engineer features, train XGBoost with Optuna-tuned hyperparameters
    - Log hyperparameters, metrics (R², RMSE), and SHAP artifacts to MLflow
    - Register model in MLflow Registry if R² > 0.85
    - Verify SHA-256 checksums on training data, reject if > 1% fails
    - Apply gradient clipping if applicable
    - _Requirements: 8.1, 8.2, 8.3, 10.7_

  - [ ] 10.3 Implement `src/modules/bioprocess/models/train_impurity.py` training script
    - Train 3 Random Forest models (HCP, aggregates, charge variants)
    - Log to MLflow, register if accuracy > 90%
    - Store SHAP artifacts
    - _Requirements: 8.1, 8.2, 8.3_

  - [ ] 10.4 Implement `src/modules/bioprocess/models/train_viability.py` training script
    - Train PyTorch LSTM with teacher forcing and MSE loss
    - Apply gradient clipping (max_norm=5.0) when gradient norms exceed 10
    - Log gradient norms to MLflow
    - Save scaler artifact alongside model
    - Register if R² > 0.80
    - _Requirements: 8.1, 8.2, 8.3, 9.4_

  - [ ] 10.5 Implement `src/modules/bioprocess/models/train_downstream.py` training script
    - Train LightGBM model, log to MLflow, register if R² > 0.75
    - Store SHAP artifacts
    - _Requirements: 8.1, 8.2, 8.3_

  - [ ] 10.6 Write unit tests for training pipelines
    - Test Optuna objective wrapper logs trials to MLflow
    - Test model registration threshold logic (register only when metrics exceed thresholds)
    - Test SHA-256 checksum validation rejects corrupted data
    - Test gradient clipping applied during LSTM training
    - _Requirements: 8.1, 8.2, 8.4, 9.4, 10.7_

- [ ] 11. Implement audit logging and GMP compliance
  - [ ] 11.1 Create audit_log database table migration (append-only, no UPDATE/DELETE) and implement AuditLogger utility in `src/modules/bioprocess/models/utils/audit_logger.py`
    - Table columns: id, user_id, batch_id, model_name, model_version, prediction_result (JSON), raw_input_features (JSON), timestamp (UTC), ip_address, event_type, reason
    - Enforce append-only constraint (no UPDATE/DELETE)
    - Store predictions in human-readable JSON format
    - Preserve raw input features alongside prediction results
    - _Requirements: 10.1, 10.2, 10.5, 10.6_

  - [ ] 11.2 Implement electronic signature requirement for model promotion to Production stage
    - Require user_id and reason for promotion events
    - Log promotion event to audit_log
    - _Requirements: 10.3_

  - [ ] 11.3 Write property test: Audit Log Completeness
    - **Property 13: Audit Log Completeness**
    - For any prediction event, audit_log entry contains user_id, batch_id, model_name, model_version, prediction result (JSON), raw input features, timestamp (UTC), and IP address
    - **Validates: Requirements 10.1, 10.5, 10.6, 12.5**

  - [ ] 11.4 Write unit tests for audit logging
    - Test audit_log entry created for each prediction
    - Test append-only constraint (UPDATE/DELETE rejected)
    - Test electronic signature required for model promotion
    - Test JSON format of prediction results
    - _Requirements: 10.1, 10.2, 10.3, 10.5_

- [ ] 12. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 13. Implement security controls and input validation
  - [ ] 13.1 Implement outlier detection and input rejection in a shared validation layer (`src/modules/bioprocess/models/utils/input_validator.py`)
    - Reject feature values that are NaN, infinity, or exceed 5 standard deviations from training distribution
    - Load training distribution statistics from MLflow artifacts
    - _Requirements: 12.1_

  - [ ] 13.2 Implement rate limiting middleware for prediction API (100 requests/minute per authenticated user)
    - _Requirements: 12.2_

  - [ ] 13.3 Implement prediction request security logging with user_id, IP address, timestamp, and feature hash for replay attack detection
    - _Requirements: 12.5_

  - [ ] 13.4 Write property test: Outlier Input Rejection
    - **Property 14: Outlier Input Rejection**
    - For any feature value that is NaN, infinity, or exceeds 5σ from training distribution, the system rejects the input before inference
    - **Validates: Requirement 12.1**

  - [ ] 13.5 Write unit tests for security controls
    - Test NaN/inf feature rejection
    - Test outlier rejection (> 5σ)
    - Test rate limiting enforcement
    - Test security audit log entries with feature hash
    - _Requirements: 12.1, 12.2, 12.5_

- [ ] 14. Wire components together via FastAPI prediction endpoints
  - [ ] 14.1 Create FastAPI router in `src/modules/bioprocess/models/router.py` with prediction endpoints
    - `POST /api/v1/predict/titer` - accepts batch_id and prediction_day, runs FeatureEngineer → TiterPredictor pipeline, logs to ModelMonitor and AuditLogger
    - `POST /api/v1/predict/impurity` - accepts batch_id and prediction_day, runs FeatureEngineer → ImpurityClassifier pipeline
    - `POST /api/v1/predict/viability` - accepts batch_id, current_day, forecast_hours, runs ViabilityTrajectoryModel
    - `POST /api/v1/predict/downstream-yield` - accepts batch_id and prediction_day, runs FeatureEngineer → DownstreamYieldModel pipeline
    - `GET /api/v1/monitor/psi/{model_name}` - returns PSI score for specified model
    - All endpoints return standardized PredictionResult with model_version
    - All endpoints pass through input validation and security layers
    - All endpoints log to audit_log
    - _Requirements: 2.1, 3.1, 4.1, 5.1, 6.2, 8.5, 9.5, 10.1, 11.1, 11.2, 11.3, 11.4, 11.5_

  - [ ] 14.2 Register the prediction router in the main FastAPI application
    - _Requirements: 11.6_

  - [ ] 14.3 Write integration tests for prediction endpoints
    - Test full titer prediction pipeline end-to-end with mocked models and DB
    - Test full impurity classification pipeline
    - Test viability forecast pipeline
    - Test downstream yield pipeline
    - Test PSI monitoring endpoint
    - Test error responses (invalid batch_id, insufficient data, model unavailable)
    - Test audit log entries created for each prediction
    - _Requirements: 2.1, 3.1, 4.1, 5.1, 6.2, 9.5, 10.1_

- [ ] 15. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design document (Properties 1-14)
- Unit tests validate specific examples and edge cases
- All models use MLflow for lifecycle management; mock MLflow in tests
- The existing M1.0/M1.1/M1.2 infrastructure (database, config, schemas) is assumed available
- Python with Poetry is the project toolchain; pytest + hypothesis for testing
