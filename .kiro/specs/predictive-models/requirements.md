# Requirements Document

## Introduction

The Predictive Models module (M1.3) provides ML-based quality prediction capabilities for biopharmaceutical manufacturing batches within the BioproSense Bioprocess Data Analytics Engine. It transforms raw process data into engineered features and uses trained ML models to predict final titer, classify impurity levels, forecast viability trajectories, and estimate downstream chromatography yield. The module integrates with MLflow for model lifecycle management, includes automated drift detection and retraining triggers, and complies with 21 CFR Part 11 and GMP data integrity requirements.

## Glossary

- **FeatureEngineer**: Component that transforms raw process_data time-series from TimescaleDB into ML-ready tabular features per batch.
- **TiterPredictor**: XGBoost-based regression model that predicts final titer (g/L) from early-stage process features.
- **ImpurityClassifier**: Random Forest classifier that predicts impurity levels (HCP, aggregates, charge variants) and classifies batches as accept or reject.
- **ViabilityTrajectoryModel**: PyTorch LSTM model that forecasts cell viability trajectory for the next 24-48 hours.
- **DownstreamYieldModel**: LightGBM model that predicts chromatography step yield from upstream process features.
- **ModelMonitor**: Component that tracks prediction distributions and detects model drift using Population Stability Index (PSI).
- **FeatureVector**: Data structure containing engineered features for a single batch at a specific prediction day.
- **PredictionResult**: Standardized data structure returned by all prediction models.
- **PSI (Population Stability Index)**: Statistical measure of distribution shift between training and production data; values above 0.2 indicate significant drift.
- **MLflow_Registry**: Model registry service for versioning, staging, and serving ML model artifacts.
- **TimescaleDB**: Time-series database storing process_data hypertable and batch metadata.
- **Redis_Cache**: In-memory cache used for storing computed feature vectors with time-to-live expiration.
- **Audit_Log**: Append-only database table recording all prediction, training, and model promotion events for GMP compliance.
- **SHAP**: SHapley Additive exPlanations method for computing feature importance values.
- **Optuna**: Hyperparameter optimization framework used for automated model tuning.

## Requirements

### Requirement 1: Feature Engineering

**User Story:** As a data scientist, I want to transform raw process time-series data into ML-ready features, so that prediction models receive consistent, high-quality input.

#### Acceptance Criteria

1. WHEN a valid batch_id and up_to_day (1-14) are provided, THE FeatureEngineer SHALL query process_data from TimescaleDB for days 0 through up_to_day and compute rolling statistics (mean, std, min, max, range), slope, AUC, coefficient of variation, and delta features per parameter per day.
2. THE FeatureEngineer SHALL produce exactly (number_of_parameters × 7 × up_to_day) features per batch, following the naming pattern {param}_{stat}_day{N}.
3. THE FeatureEngineer SHALL ensure all computed feature values are finite (no NaN, infinity, or negative infinity).
4. WHEN computed features are available, THE FeatureEngineer SHALL cache the FeatureVector in Redis_Cache with a 1-hour TTL using the key pattern features:{batch_id}:{up_to_day}.
5. WHEN a cached FeatureVector exists and has not expired, THE FeatureEngineer SHALL return the cached result without recomputing.
6. WHEN a parameter has missing data points for a given day, THE FeatureEngineer SHALL apply forward-fill from the most recent available value.
7. IF fewer than 10 data points exist for any parameter in the requested day range, THEN THE FeatureEngineer SHALL raise an InsufficientDataError with details about the required and available data point counts.
8. WHEN the same batch_id and up_to_day are requested within the cache TTL window, THE FeatureEngineer SHALL return identical feature values.

### Requirement 2: Titer Prediction

**User Story:** As a process engineer, I want to predict final titer from early-stage process data, so that I can identify underperforming batches before harvest.

#### Acceptance Criteria

1. WHEN a valid FeatureVector is provided, THE TiterPredictor SHALL load the XGBoost model from MLflow_Registry and return a predicted titer value in grams per liter.
2. THE TiterPredictor SHALL constrain all predicted titer values to the biologically valid range of 0.0 to 20.0 g/L.
3. WHEN confidence intervals are requested, THE TiterPredictor SHALL compute a 90% prediction interval using quantile regression and return lower and upper bounds where the lower bound is less than the upper bound.
4. THE TiterPredictor SHALL compute SHAP feature importances and return the top 10 features sorted by absolute SHAP value.
5. THE TiterPredictor SHALL validate that the input feature DataFrame contains all columns matching the training schema before performing inference.
6. IF the input features contain non-finite values, THEN THE TiterPredictor SHALL reject the input with a descriptive error.
7. THE TiterPredictor SHALL cache the loaded model in memory and reload only when a new version is promoted to Production stage in MLflow_Registry.
8. IF MLflow_Registry is unavailable, THEN THE TiterPredictor SHALL retry with exponential backoff (3 attempts) and fall back to a cached model version if all retries fail.

### Requirement 3: Impurity Classification

**User Story:** As a quality assurance analyst, I want to classify batches as accept or reject based on predicted impurity levels, so that I can make early quality decisions.

#### Acceptance Criteria

1. WHEN a valid FeatureVector is provided, THE ImpurityClassifier SHALL predict HCP (ppm), aggregates (percent), and charge variant (percent) levels using separate Random Forest models.
2. THE ImpurityClassifier SHALL classify a batch as "accept" when predicted HCP is below 100 ppm, aggregates are below 5 percent, and charge variants are below 10 percent, and classify as "reject" otherwise.
3. THE ImpurityClassifier SHALL return a confidence score for the classification decision.
4. THE ImpurityClassifier SHALL log each classification decision to the Audit_Log with batch_id, predicted impurity values, classification result, and timestamp.
5. THE ImpurityClassifier SHALL load models from MLflow_Registry and cache them in memory for the application lifecycle.

### Requirement 4: Viability Trajectory Forecasting

**User Story:** As a cell culture scientist, I want to forecast viability trajectory for the next 24-48 hours, so that I can receive early warnings of viability decline.

#### Acceptance Criteria

1. WHEN a valid batch_id, current_day (1-14), and forecast_hours (1-48) are provided, THE ViabilityTrajectoryModel SHALL query the last 24 hours of VCD, glucose, lactate, and viability data and generate hourly viability predictions.
2. THE ViabilityTrajectoryModel SHALL return a forecast list with length equal to the requested forecast_hours, where each entry contains hour number, timestamp, and viability percentage.
3. THE ViabilityTrajectoryModel SHALL constrain all predicted viability values to the range 0.0 to 100.0 percent.
4. WHEN any predicted viability value falls below 80 percent, THE ViabilityTrajectoryModel SHALL set alert_triggered to true and record the timestamp of the first predicted drop as alert_time.
5. WHEN no predicted viability value falls below 80 percent, THE ViabilityTrajectoryModel SHALL set alert_triggered to false and alert_time to null.
6. THE ViabilityTrajectoryModel SHALL normalize input sequences using the stored scaler from the MLflow training run and denormalize outputs before returning.
7. IF fewer than 24 hours of historical data exist for any required parameter, THEN THE ViabilityTrajectoryModel SHALL raise an InsufficientDataError.

### Requirement 5: Downstream Yield Prediction

**User Story:** As a downstream process engineer, I want to predict chromatography yield from upstream features, so that I can plan purification operations and identify at-risk batches.

#### Acceptance Criteria

1. WHEN a valid FeatureVector is provided, THE DownstreamYieldModel SHALL predict chromatography yield as a percentage using the LightGBM model from MLflow_Registry.
2. THE DownstreamYieldModel SHALL compute a 90% confidence interval for the predicted yield with lower bound less than upper bound.
3. THE DownstreamYieldModel SHALL classify risk level as "low" when predicted yield exceeds 85 percent, "medium" when predicted yield is between 70 and 85 percent inclusive, and "high" when predicted yield is below 70 percent.
4. THE DownstreamYieldModel SHALL log predictions to the Audit_Log for downstream process optimization tracking.

### Requirement 6: Model Drift Detection and Monitoring

**User Story:** As an ML engineer, I want to detect when production data distributions drift from training data, so that I can trigger model retraining before prediction quality degrades.

#### Acceptance Criteria

1. WHEN a prediction is made by any model, THE ModelMonitor SHALL log the prediction features, result, batch_id, and timestamp to the model_predictions table.
2. WHEN PSI calculation is requested for a model, THE ModelMonitor SHALL compute the Population Stability Index by comparing the training feature distribution with the production feature distribution over the specified window (7-90 days).
3. THE ModelMonitor SHALL return a PSI score that is non-negative (greater than or equal to 0.0).
4. WHEN the computed PSI score is 0.2 or greater, THE ModelMonitor SHALL trigger a retraining alert by queuing a Celery retraining task and sending a notification to the ML team.
5. THE ModelMonitor SHALL log the PSI score as a metric in MLflow with the key {model_name}_psi.
6. IF fewer than 100 production predictions exist for the specified window, THEN THE ModelMonitor SHALL raise an InsufficientDataError rather than computing an unreliable PSI score.
7. THE ModelMonitor SHALL weight PSI contributions per feature by the feature importance scores from the training run.

### Requirement 7: Data Validation

**User Story:** As a system operator, I want all inputs to be validated before processing, so that invalid data does not corrupt predictions or model state.

#### Acceptance Criteria

1. THE FeatureEngineer SHALL validate that batch_id matches the pattern [A-Z]{3}-\d{4}-\d{3}.
2. THE FeatureEngineer SHALL validate that up_to_day is an integer in the range 1 to 14 inclusive.
3. THE FeatureVector SHALL validate that all feature values are finite before being passed to any prediction model.
4. THE PredictionResult SHALL validate that model_version follows semantic versioning format.
5. THE PredictionResult SHALL validate that confidence_interval lower bound is strictly less than the upper bound when a confidence interval is provided.
6. IF any validation check fails, THEN the validating component SHALL return a descriptive error message identifying the specific validation failure.

### Requirement 8: Model Lifecycle Management

**User Story:** As an ML engineer, I want models tracked, versioned, and served through MLflow, so that I can manage the full model lifecycle with reproducibility.

#### Acceptance Criteria

1. WHEN a model is trained, THE training pipeline SHALL log all hyperparameters, metrics, and artifacts to MLflow under the appropriate experiment.
2. WHEN a trained model meets the validation threshold (R² > 0.85 for TiterPredictor, accuracy > 90% for ImpurityClassifier, R² > 0.80 for ViabilityTrajectoryModel, R² > 0.75 for DownstreamYieldModel), THE training pipeline SHALL register the model in MLflow_Registry.
3. THE training pipeline SHALL store SHAP feature importance artifacts alongside each trained model in MLflow.
4. WHEN Optuna hyperparameter tuning is executed, THE training pipeline SHALL log each trial's parameters and objective value to MLflow.
5. THE PredictionResult SHALL include the model_version string for every prediction to enable traceability.

### Requirement 9: Error Handling and Recovery

**User Story:** As a system operator, I want the system to handle failures gracefully, so that transient errors do not cause data loss or incorrect predictions.

#### Acceptance Criteria

1. IF MLflow_Registry is unavailable during model loading, THEN the loading component SHALL retry with exponential backoff (3 attempts at 1s, 2s, 4s intervals) and fall back to a cached model version if all retries fail.
2. IF TimescaleDB is unavailable during feature engineering, THEN THE FeatureEngineer SHALL retry the database connection with exponential backoff (3 attempts) and return HTTP 503 if all retries fail.
3. IF a prediction falls outside the valid range, THEN THE TiterPredictor SHALL clip the value to the valid range, flag the prediction as "clipped" in response metadata, and log a warning to MLflow.
4. IF gradient norms exceed 10 during LSTM training, THEN THE training pipeline SHALL apply gradient clipping with max_norm of 5.0 and log gradient norms to MLflow.
5. WHEN any error occurs during prediction, THE system SHALL log the error details to the application log with sufficient context for debugging without exposing internal model details to the client.

### Requirement 10: GMP Compliance and Audit Logging

**User Story:** As a quality compliance officer, I want all predictions and model changes recorded in an immutable audit trail, so that the system meets 21 CFR Part 11 and GMP data integrity requirements.

#### Acceptance Criteria

1. THE system SHALL log every prediction event to the Audit_Log table with user_id, batch_id, model_name, model_version, prediction result, timestamp (UTC), and IP address.
2. THE Audit_Log table SHALL be append-only with no UPDATE or DELETE operations permitted.
3. WHEN a model is promoted to Production stage in MLflow_Registry, THE system SHALL require an electronic signature (user_id and reason) and log the promotion event to the Audit_Log.
4. THE system SHALL retain all prediction records and audit entries for a minimum of 2 years.
5. THE system SHALL store predictions in human-readable JSON format to satisfy the legibility requirement of ALCOA+ data integrity principles.
6. THE system SHALL preserve raw input features alongside each prediction result to satisfy the originality requirement of ALCOA+ data integrity principles.
7. WHEN training data is used for model training, THE training pipeline SHALL verify SHA-256 checksums on all process_data and reject training if more than 1 percent of data fails checksum validation.

### Requirement 11: Performance

**User Story:** As a system architect, I want the prediction system to meet latency and throughput targets, so that predictions are available in near-real-time for operational decisions.

#### Acceptance Criteria

1. THE FeatureEngineer SHALL complete feature engineering for a 7-day window in less than 2 seconds at the 95th percentile.
2. THE TiterPredictor SHALL complete a single-batch prediction including SHAP computation in less than 500 milliseconds at the 95th percentile.
3. THE ViabilityTrajectoryModel SHALL complete a 48-hour forecast in less than 1 second at the 95th percentile.
4. THE ImpurityClassifier SHALL complete a classification in less than 300 milliseconds at the 95th percentile.
5. THE ModelMonitor SHALL complete PSI calculation for a 30-day window in less than 5 seconds at the 95th percentile.
6. THE system SHALL support at least 100 concurrent prediction requests per second.

### Requirement 12: Security

**User Story:** As a security engineer, I want prediction inputs validated and access controlled, so that the system is protected against adversarial inputs and unauthorized access.

#### Acceptance Criteria

1. THE system SHALL reject feature values that are NaN, infinity, or exceed 5 standard deviations from the training distribution.
2. THE system SHALL rate-limit the prediction API to 100 requests per minute per authenticated user.
3. THE MLflow_Registry SHALL require OAuth2 with JWT authentication for all access, with role-based permissions (ml_engineer for read/write, api_service for read-only).
4. THE system SHALL encrypt model artifacts at rest using server-side encryption.
5. THE system SHALL log all prediction requests to the security audit log with user_id, IP address, timestamp, and a feature hash to detect replay attacks.
