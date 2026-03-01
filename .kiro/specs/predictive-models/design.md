# Design Document: Predictive Models Module (M1.3)

## Overview

The Predictive Models module provides ML-based quality prediction capabilities for biopharmaceutical manufacturing batches. It enables early prediction of final titer, impurity classification, viability trajectory forecasting, and downstream yield estimation using process data from Days 0-N of culture. The module integrates with MLflow for model tracking, versioning, and serving, and includes automated hyperparameter tuning, model monitoring, and drift detection to ensure production-grade reliability.

This module builds on the existing Data Ingestion (M1.1) and Batch Analytics (M1.2) infrastructure, consuming process_data from TimescaleDB and providing prediction endpoints via FastAPI (M1.5).

## Architecture

### System Components

```mermaid
graph TB
    subgraph "Data Layer"
        TSDB[(TimescaleDB<br/>process_data)]
        MLFLOW[(MLflow<br/>Model Registry)]
    end
    
    subgraph "Feature Engineering"
        FE[FeatureEngineer]
        FE_CACHE[Feature Cache<br/>Redis]
    end
    
    subgraph "ML Models"
        TITER[TiterPredictor<br/>XGBoost]
        IMPURITY[ImpurityClassifier<br/>Random Forest]
        VIABILITY[ViabilityTrajectoryModel<br/>LSTM PyTorch]
        DOWNSTREAM[DownstreamYieldModel<br/>Gradient Boosting]
    end
    
    subgraph "Training Pipeline"
        OPTUNA[Optuna<br/>Hyperparameter Tuning]
        TRAIN[Training Scripts]
    end
    
    subgraph "Serving Layer"
        API[FastAPI Endpoints]
        MONITOR[Model Monitor<br/>Drift Detection]
    end
    
    TSDB -->|Raw Data| FE
    FE -->|Features| FE_CACHE
    FE_CACHE -->|Cached Features| TITER
    FE_CACHE -->|Cached Features| IMPURITY
    FE_CACHE -->|Time Series| VIABILITY
    FE_CACHE -->|Features| DOWNSTREAM
    
    TRAIN -->|Log Experiments| MLFLOW
    OPTUNA -->|Best Params| TRAIN
    MLFLOW -->|Load Models| API
    
    API -->|Predictions| MONITOR
    MONITOR -->|PSI > 0.2| TRAIN
    
    TITER -.->|Predict| API
    IMPURITY -.->|Classify| API
    VIABILITY -.->|Forecast| API
    DOWNSTREAM -.->|Estimate| API
```

### Data Flow

```mermaid
sequenceDiagram
    participant Client
    participant API
    participant FeatureEngineer
    participant Cache
    participant Model
    participant MLflow
    participant Monitor
    participant TSDB
    
    Client->>API: POST /predict-titer<br/>{batch_id, prediction_day}
    API->>Cache: Check feature cache
    
    alt Cache Miss
        Cache-->>API: Not found
        API->>FeatureEngineer: engineer_features(batch_id, day)
        FeatureEngineer->>TSDB: Query process_data<br/>Days 0-N
        TSDB-->>FeatureEngineer: Raw time-series
        FeatureEngineer->>FeatureEngineer: Compute rolling stats,<br/>slopes, AUC, variability
        FeatureEngineer-->>API: Feature DataFrame
        API->>Cache: Store features (TTL 1h)
    else Cache Hit
        Cache-->>API: Cached features
    end
    
    API->>Model: predict(features)
    Model->>MLflow: Load model if not cached
    MLflow-->>Model: Model artifact
    Model->>Model: XGBoost inference
    Model-->>API: {titer, CI_90, version}
    
    API->>Monitor: Log prediction distribution
    Monitor->>Monitor: Calculate PSI
    
    alt PSI > 0.2
        Monitor->>API: Trigger retraining alert
    end
    
    API-->>Client: Prediction response
```

## Components and Interfaces

### Component 1: FeatureEngineer

**Purpose**: Transforms raw process_data time-series into ML-ready tabular features per batch

**Interface**:
```python
class FeatureEngineer:
    def __init__(self, db_session: AsyncSession, cache: Optional[Redis] = None):
        """Initialize with database session and optional Redis cache."""
        pass
    
    async def engineer_features(
        self,
        batch_id: str,
        up_to_day: int,
        parameters: Optional[list[str]] = None
    ) -> pd.DataFrame:
        """
        Extract features from Days 0 to up_to_day for a batch.
        
        Args:
            batch_id: Batch identifier
            up_to_day: Last day to include (1-14)
            parameters: List of parameters (defaults to all critical params)
        
        Returns:
            DataFrame with one row per batch, columns = engineered features
        """
        pass
```

**Responsibilities**:
- Query process_data from TimescaleDB for specified batch and day range
- Compute rolling statistics (mean, std, min, max) per parameter per day
- Calculate slopes (linear regression) for each parameter over time windows
- Compute area-under-curve (AUC) for cumulative metrics
- Calculate variability metrics (CV, range) per parameter
- Cache computed features in Redis with 1-hour TTL
- Handle missing data points gracefully (forward-fill, interpolation)

**Feature Schema**:

```
Features per parameter (pH, DO, temperature, glucose, lactate, VCD, titer, viability):
- {param}_mean_day{N}: Rolling mean for day N
- {param}_std_day{N}: Rolling std for day N
- {param}_slope_day{N}: Linear slope over days 0-N
- {param}_auc_day{N}: Area under curve days 0-N
- {param}_cv_day{N}: Coefficient of variation for day N
- {param}_range_day{N}: Max - Min for day N
- {param}_delta_day{N}: Change from previous day

Total features: 8 parameters × 7 feature types × N days = 56N features
```

### Component 2: TiterPredictor

**Purpose**: Predicts final titer (g/L) from early-stage process features using XGBoost

**Interface**:
```python
class TiterPredictor:
    def __init__(self, model_uri: str = "models:/TiterPredictor/Production"):
        """Load model from MLflow Registry."""
        pass
    
    def predict(
        self,
        features: pd.DataFrame,
        return_confidence: bool = True
    ) -> dict[str, Any]:
        """
        Predict final titer with confidence interval.
        
        Args:
            features: Feature DataFrame from FeatureEngineer
            return_confidence: Whether to compute 90% prediction interval
        
        Returns:
            {
                "predicted_titer_g_l": float,
                "confidence_interval_90": (lower, upper),
                "model_version": str,
                "feature_importances": dict[str, float]
            }
        """
        pass
```


**Responsibilities**:
- Load XGBoost model from MLflow Registry
- Validate input feature schema matches training schema
- Perform inference with quantile regression for confidence intervals
- Compute SHAP feature importances for explainability
- Cache model in memory to avoid repeated MLflow loads
- Handle model loading failures gracefully (fallback to baseline)

**Model Architecture**:
- Algorithm: XGBoost Regressor with quantile regression
- Hyperparameters: max_depth=6, n_estimators=200, learning_rate=0.05
- Input: 56N features (N=7 for Day 7 prediction)
- Output: Scalar titer prediction + quantiles (0.05, 0.95)
- Training target: final_titer_g_l from batches table
- Performance target: R² > 0.85 on validation set

### Component 3: ImpurityClassifier

**Purpose**: Classifies batches as accept/reject based on impurity levels

**Interface**:
```python
class ImpurityClassifier:
    def __init__(self, model_uri: str = "models:/ImpurityClassifier/Production"):
        """Load model from MLflow Registry."""
        pass
    
    def classify(
        self,
        features: pd.DataFrame
    ) -> dict[str, Any]:
        """
        Classify batch quality based on predicted impurities.
        
        Returns:
            {
                "classification": "accept" | "reject",
                "confidence": float,
                "impurity_predictions": {
                    "HCP_ppm": float,
                    "aggregates_pct": float,
                    "charge_variants_pct": float
                },
                "model_version": str
            }
        """
        pass
```


**Responsibilities**:
- Load Random Forest classifier from MLflow
- Predict HCP, aggregates, and charge variant levels
- Apply acceptance thresholds (HCP < 100 ppm, aggregates < 5%, variants < 10%)
- Return binary classification with confidence score
- Log classification decisions to audit_log

**Model Architecture**:
- Algorithm: Random Forest Classifier (3 separate models for each impurity type)
- Hyperparameters: n_estimators=100, max_depth=10, min_samples_split=5
- Input: Same 56N features as TiterPredictor
- Output: Binary classification + impurity level predictions
- Performance target: Accuracy > 90% on test set

### Component 4: ViabilityTrajectoryModel

**Purpose**: Forecasts viability trajectory for next 24-48 hours using LSTM

**Interface**:
```python
class ViabilityTrajectoryModel:
    def __init__(self, model_uri: str = "models:/ViabilityTrajectory/Production"):
        """Load PyTorch LSTM model from MLflow."""
        pass
    
    def forecast(
        self,
        batch_id: str,
        current_day: int,
        forecast_hours: int = 48
    ) -> dict[str, Any]:
        """
        Forecast viability trajectory.
        
        Returns:
            {
                "forecast": list[dict[str, float]],  # [{hour, viability_pct}]
                "alert_triggered": bool,
                "alert_time": Optional[datetime],
                "model_version": str
            }
        """
        pass
```


**Responsibilities**:
- Load PyTorch LSTM model from MLflow
- Query time-series data (VCD, glucose, lactate, viability) up to current day
- Normalize input sequences using stored scaler
- Generate hourly predictions for next 24-48 hours
- Trigger alert if any predicted viability < 80%
- Return forecast trajectory with timestamps

**Model Architecture**:
- Algorithm: LSTM (2 layers, 64 hidden units per layer)
- Framework: PyTorch 2.1+
- Input: Sequence of (VCD, glucose, lactate, viability) with lookback=24 hours
- Output: Sequence of viability predictions for next 48 hours
- Training: Teacher forcing with MSE loss
- Performance target: Alert ≥ 24h before viability drop in backtesting

### Component 5: DownstreamYieldModel

**Purpose**: Predicts chromatography step yield from upstream features

**Interface**:
```python
class DownstreamYieldModel:
    def __init__(self, model_uri: str = "models:/DownstreamYield/Production"):
        """Load Gradient Boosting model from MLflow."""
        pass
    
    def predict_yield(
        self,
        features: pd.DataFrame
    ) -> dict[str, Any]:
        """
        Predict downstream chromatography yield.
        
        Returns:
            {
                "predicted_yield_pct": float,
                "confidence_interval_90": (lower, upper),
                "risk_level": "low" | "medium" | "high",
                "model_version": str
            }
        """
        pass
```


**Responsibilities**:
- Load Gradient Boosting model from MLflow
- Predict chromatography yield percentage
- Classify risk level based on predicted yield thresholds
- Provide early warning for batches likely to fail downstream
- Log predictions for downstream process optimization

**Model Architecture**:
- Algorithm: LightGBM Gradient Boosting Regressor
- Hyperparameters: num_leaves=31, max_depth=8, learning_rate=0.05
- Input: Upstream process features (titer, impurities, process stability)
- Output: Predicted yield percentage (0-100%)
- Risk thresholds: Low (>85%), Medium (70-85%), High (<70%)

### Component 6: ModelMonitor

**Purpose**: Tracks prediction distributions and detects model drift

**Interface**:
```python
class ModelMonitor:
    def __init__(self, db_session: AsyncSession, mlflow_client: MlflowClient):
        """Initialize with database and MLflow client."""
        pass
    
    async def log_prediction(
        self,
        model_name: str,
        features: pd.DataFrame,
        prediction: Any,
        batch_id: str
    ) -> None:
        """Log prediction for drift monitoring."""
        pass
    
    async def calculate_psi(
        self,
        model_name: str,
        window_days: int = 30
    ) -> float:
        """
        Calculate Population Stability Index (PSI).
        
        Returns:
            PSI score (0 = no drift, >0.2 = significant drift)
        """
        pass
```


**Responsibilities**:
- Log all predictions with features and timestamps
- Calculate PSI between training and production distributions
- Trigger retraining alerts when PSI > 0.2
- Track model performance metrics over time
- Store monitoring data in MLflow and TimescaleDB

## Data Models

### FeatureVector

```python
@dataclass
class FeatureVector:
    """Engineered features for a single batch at a specific day."""
    batch_id: str
    prediction_day: int
    features: dict[str, float]  # Feature name -> value
    feature_names: list[str]
    timestamp: datetime
    
    def to_dataframe(self) -> pd.DataFrame:
        """Convert to single-row DataFrame for model input."""
        return pd.DataFrame([self.features])
```

**Validation Rules**:
- batch_id must match pattern [A-Z]{3}-\d{4}-\d{3}
- prediction_day must be in range [1, 14]
- features dict must contain all expected feature names
- All feature values must be finite (no NaN, inf)

### PredictionResult

```python
@dataclass
class PredictionResult:
    """Result from any prediction model."""
    model_name: str
    model_version: str
    batch_id: str
    prediction_day: int
    prediction: float | dict[str, Any]
    confidence_interval: Optional[tuple[float, float]]
    feature_importances: Optional[dict[str, float]]
    timestamp: datetime
```


**Validation Rules**:
- model_name must be one of: TiterPredictor, ImpurityClassifier, ViabilityTrajectory, DownstreamYield
- model_version must follow semantic versioning (e.g., "1.2.3")
- prediction must be appropriate type for model (float for regression, dict for classification)
- confidence_interval must have lower < upper if provided

### ModelConfig

```python
@dataclass
class ModelConfig:
    """Configuration for a trained model."""
    model_name: str
    model_type: str  # "xgboost", "random_forest", "lstm", "lightgbm"
    hyperparameters: dict[str, Any]
    feature_names: list[str]
    training_date: datetime
    performance_metrics: dict[str, float]  # R2, RMSE, accuracy, etc.
    mlflow_run_id: str
    mlflow_model_uri: str
```

## Algorithmic Pseudocode

### Feature Engineering Algorithm

```python
ALGORITHM engineer_features(batch_id, up_to_day, parameters)
INPUT: batch_id (string), up_to_day (integer 1-14), parameters (list of strings)
OUTPUT: feature_vector (FeatureVector dataclass)

PRECONDITIONS:
- batch_id exists in batches table
- up_to_day >= 1 AND up_to_day <= 14
- parameters list is non-empty
- process_data exists for batch_id for days 0 to up_to_day

POSTCONDITIONS:
- Returns FeatureVector with all expected features
- All feature values are finite (no NaN or inf)
- Feature vector is cached in Redis with 1-hour TTL
- If insufficient data, raises InsufficientDataError

BEGIN
  // Step 1: Check cache
  cache_key ← f"features:{batch_id}:{up_to_day}"
  cached_features ← redis.get(cache_key)
  
  IF cached_features IS NOT NULL THEN
    RETURN deserialize(cached_features)
  END IF
  
  // Step 2: Query raw data from TimescaleDB
  batch ← db.query(Batch).filter(batch_id == batch_id).first()
  ASSERT batch IS NOT NULL, "Batch not found"
  
  start_time ← batch.start_date
  end_time ← start_time + timedelta(days=up_to_day)
  
  raw_data ← {}
  FOR EACH param IN parameters DO
    query ← SELECT time, parameter_value 
            FROM process_data 
            WHERE batch_id = batch_id 
              AND parameter_name = param 
              AND time >= start_time 
              AND time <= end_time
            ORDER BY time
    
    data_points ← execute(query)
    
    IF length(data_points) < 10 THEN
      RAISE InsufficientDataError(param, required=10, available=length(data_points))
    END IF
    
    raw_data[param] ← data_points
  END FOR
```

  
  // Step 3: Compute features per parameter per day
  features ← {}
  
  FOR day IN range(1, up_to_day + 1) DO
    day_start ← start_time + timedelta(days=day - 1)
    day_end ← start_time + timedelta(days=day)
    
    FOR EACH param IN parameters DO
      // Filter data for current day
      day_data ← filter(raw_data[param], time >= day_start AND time < day_end)
      
      IF length(day_data) == 0 THEN
        // Use forward-fill from previous day
        day_data ← get_last_value(raw_data[param], before=day_start)
      END IF
      
      values ← [dp.parameter_value FOR dp IN day_data]
      
      // Rolling statistics
      features[f"{param}_mean_day{day}"] ← mean(values)
      features[f"{param}_std_day{day}"] ← std(values)
      features[f"{param}_min_day{day}"] ← min(values)
      features[f"{param}_max_day{day}"] ← max(values)
      features[f"{param}_range_day{day}"] ← max(values) - min(values)
      
      // Coefficient of variation
      IF mean(values) != 0 THEN
        features[f"{param}_cv_day{day}"] ← std(values) / mean(values) * 100
      ELSE
        features[f"{param}_cv_day{day}"] ← 0.0
      END IF
      
      // Slope (linear regression over days 0 to current day)
      all_values_to_day ← filter(raw_data[param], time <= day_end)
      times ← [dp.time FOR dp IN all_values_to_day]
      vals ← [dp.parameter_value FOR dp IN all_values_to_day]
      slope ← linear_regression_slope(times, vals)
      features[f"{param}_slope_day{day}"] ← slope
      
      // Area under curve (trapezoidal integration)
      auc ← trapezoidal_integration(times, vals)
      features[f"{param}_auc_day{day}"] ← auc
      
      // Delta from previous day
      IF day > 1 THEN
        prev_mean ← features[f"{param}_mean_day{day-1}"]
        features[f"{param}_delta_day{day}"] ← mean(values) - prev_mean
      ELSE
        features[f"{param}_delta_day{day}"] ← 0.0
      END IF
    END FOR
  END FOR
  
  // Step 4: Validate all features are finite
  FOR EACH feature_name, feature_value IN features DO
    ASSERT is_finite(feature_value), f"Feature {feature_name} is not finite"
  END FOR
  
  // Step 5: Create FeatureVector
  feature_vector ← FeatureVector(
    batch_id=batch_id,
    prediction_day=up_to_day,
    features=features,
    feature_names=list(features.keys()),
    timestamp=now()
  )
  
  // Step 6: Cache result
  redis.set(cache_key, serialize(feature_vector), ttl=3600)
  
  RETURN feature_vector
END

LOOP INVARIANTS:
- All processed days have complete feature sets
- All feature values remain finite throughout computation
- raw_data dictionary contains data for all parameters
```


### Titer Prediction Algorithm

```python
ALGORITHM predict_titer(features, return_confidence)
INPUT: features (pd.DataFrame), return_confidence (boolean)
OUTPUT: prediction_result (dict)

PRECONDITIONS:
- features DataFrame has exactly one row
- features contains all expected feature columns
- All feature values are finite
- XGBoost model is loaded from MLflow

POSTCONDITIONS:
- Returns prediction_result with titer, confidence interval, version
- Prediction is in valid range [0, 20] g/L
- If return_confidence=True, confidence_interval is provided
- Feature importances are computed using SHAP

BEGIN
  // Step 1: Validate input features
  expected_features ← model.feature_names
  ASSERT set(features.columns) == set(expected_features), "Feature mismatch"
  
  FOR EACH col IN features.columns DO
    ASSERT all(is_finite(features[col])), f"Non-finite values in {col}"
  END FOR
  
  // Step 2: Reorder features to match training order
  features_ordered ← features[expected_features]
  
  // Step 3: Make prediction
  predicted_titer ← model.predict(features_ordered)[0]
  
  // Step 4: Compute confidence interval using quantile regression
  IF return_confidence THEN
    lower_bound ← model.predict(features_ordered, quantile=0.05)[0]
    upper_bound ← model.predict(features_ordered, quantile=0.95)[0]
    confidence_interval ← (lower_bound, upper_bound)
  ELSE
    confidence_interval ← NULL
  END IF
  
  // Step 5: Compute SHAP feature importances
  explainer ← shap.TreeExplainer(model)
  shap_values ← explainer.shap_values(features_ordered)
  
  feature_importances ← {}
  FOR i IN range(length(expected_features)) DO
    feature_importances[expected_features[i]] ← abs(shap_values[0][i])
  END FOR
  
  // Sort by importance and take top 10
  top_features ← sort(feature_importances, reverse=True)[:10]
  
  // Step 6: Validate prediction is in valid range
  ASSERT 0.0 <= predicted_titer <= 20.0, "Prediction out of valid range"
  
  // Step 7: Create result
  result ← {
    "predicted_titer_g_l": predicted_titer,
    "confidence_interval_90": confidence_interval,
    "model_version": model.version,
    "feature_importances": top_features
  }
  
  RETURN result
END
```


### Viability Trajectory Forecasting Algorithm

```python
ALGORITHM forecast_viability(batch_id, current_day, forecast_hours)
INPUT: batch_id (string), current_day (integer), forecast_hours (integer)
OUTPUT: forecast_result (dict)

PRECONDITIONS:
- batch_id exists in batches table
- current_day >= 1 AND current_day <= 14
- forecast_hours >= 1 AND forecast_hours <= 48
- LSTM model is loaded from MLflow
- Sufficient historical data exists (at least 24 hours)

POSTCONDITIONS:
- Returns forecast with hourly viability predictions
- Alert triggered if any predicted viability < 80%
- All predictions are in valid range [0, 100]%
- Forecast length equals forecast_hours

BEGIN
  // Step 1: Query historical time-series data
  batch ← db.query(Batch).filter(batch_id == batch_id).first()
  ASSERT batch IS NOT NULL, "Batch not found"
  
  start_time ← batch.start_date
  current_time ← start_time + timedelta(days=current_day)
  lookback_time ← current_time - timedelta(hours=24)
  
  parameters ← ["VCD", "glucose", "lactate", "viability"]
  historical_data ← {}
  
  FOR EACH param IN parameters DO
    query ← SELECT time, parameter_value 
            FROM process_data 
            WHERE batch_id = batch_id 
              AND parameter_name = param 
              AND time >= lookback_time 
              AND time <= current_time
            ORDER BY time
    
    data_points ← execute(query)
    
    IF length(data_points) < 24 THEN
      RAISE InsufficientDataError(param, required=24, available=length(data_points))
    END IF
    
    historical_data[param] ← data_points
  END FOR
  
  // Step 2: Prepare input sequence
  // Resample to hourly intervals
  hourly_data ← resample_to_hourly(historical_data, lookback_time, current_time)
  
  // Normalize using stored scaler
  scaler ← load_scaler_from_mlflow(model.run_id)
  normalized_data ← scaler.transform(hourly_data)
  
  // Reshape to (1, sequence_length, num_features) for LSTM
  input_sequence ← reshape(normalized_data, (1, 24, 4))
  
  // Step 3: Generate forecast
  model.eval()  // Set to evaluation mode
  forecast_normalized ← []
  
  current_sequence ← input_sequence
  
  FOR hour IN range(forecast_hours) DO
    // Predict next hour
    with torch.no_grad():
      prediction ← model(current_sequence)
    
    forecast_normalized.append(prediction[0])
    
    // Update sequence for next prediction (sliding window)
    current_sequence ← concatenate(current_sequence[:, 1:, :], prediction)
  END FOR
  
  // Step 4: Denormalize predictions
  forecast_denormalized ← scaler.inverse_transform(forecast_normalized)
  
  // Extract viability column (index 3)
  viability_forecast ← forecast_denormalized[:, 3]
```

  
  // Step 5: Check for alert conditions
  alert_triggered ← FALSE
  alert_time ← NULL
  
  FOR hour IN range(forecast_hours) DO
    IF viability_forecast[hour] < 80.0 THEN
      alert_triggered ← TRUE
      alert_time ← current_time + timedelta(hours=hour + 1)
      BREAK
    END IF
  END FOR
  
  // Step 6: Format forecast output
  forecast_list ← []
  FOR hour IN range(forecast_hours) DO
    forecast_list.append({
      "hour": hour + 1,
      "timestamp": current_time + timedelta(hours=hour + 1),
      "viability_pct": clip(viability_forecast[hour], 0.0, 100.0)
    })
  END FOR
  
  // Step 7: Create result
  result ← {
    "forecast": forecast_list,
    "alert_triggered": alert_triggered,
    "alert_time": alert_time,
    "model_version": model.version,
    "forecast_horizon_hours": forecast_hours
  }
  
  RETURN result
END

LOOP INVARIANTS:
- current_sequence always has shape (1, 24, 4)
- All viability predictions remain in range [0, 100]
- forecast_list length equals number of iterations
```

### Model Drift Detection Algorithm (PSI)

```python
ALGORITHM calculate_psi(model_name, window_days)
INPUT: model_name (string), window_days (integer)
OUTPUT: psi_score (float)

PRECONDITIONS:
- model_name is valid model identifier
- window_days >= 7 AND window_days <= 90
- Training distribution is stored in MLflow
- Production predictions exist for at least window_days

POSTCONDITIONS:
- Returns PSI score in range [0, ∞)
- PSI < 0.1: No significant drift
- 0.1 <= PSI < 0.2: Moderate drift
- PSI >= 0.2: Significant drift (trigger retraining)

BEGIN
  // Step 1: Load training distribution from MLflow
  training_run ← mlflow.get_run(model_name, stage="Production")
  training_dist ← load_artifact(training_run, "feature_distribution.json")
  
  // Step 2: Query production predictions from last N days
  cutoff_time ← now() - timedelta(days=window_days)
  
  query ← SELECT features, prediction, timestamp
          FROM model_predictions
          WHERE model_name = model_name
            AND timestamp >= cutoff_time
          ORDER BY timestamp
  
  production_data ← execute(query)
  
  IF length(production_data) < 100 THEN
    RAISE InsufficientDataError("PSI calculation", required=100, available=length(production_data))
  END IF
  
  // Step 3: Compute production distribution
  production_features ← [row.features FOR row IN production_data]
  production_dist ← compute_distribution(production_features, bins=10)
  
  // Step 4: Calculate PSI per feature
  psi_per_feature ← {}
  
  FOR EACH feature_name IN training_dist.keys() DO
    training_bins ← training_dist[feature_name]
    production_bins ← production_dist[feature_name]
    
    psi ← 0.0
    
    FOR i IN range(10) DO
      expected_pct ← training_bins[i]
      actual_pct ← production_bins[i]
      
      // Avoid division by zero
      IF expected_pct == 0 OR actual_pct == 0 THEN
        CONTINUE
      END IF
      
      psi ← psi + (actual_pct - expected_pct) * log(actual_pct / expected_pct)
    END FOR
    
    psi_per_feature[feature_name] ← psi
  END FOR
  
  // Step 5: Aggregate PSI (weighted average by feature importance)
  feature_importances ← load_artifact(training_run, "feature_importances.json")
  
  total_psi ← 0.0
  total_weight ← 0.0
  
  FOR EACH feature_name, psi_value IN psi_per_feature DO
    weight ← feature_importances.get(feature_name, 1.0)
    total_psi ← total_psi + (psi_value * weight)
    total_weight ← total_weight + weight
  END FOR
  
  psi_score ← total_psi / total_weight
  
  // Step 6: Log PSI to MLflow
  mlflow.log_metric(f"{model_name}_psi", psi_score, step=now())
  
  // Step 7: Trigger retraining if needed
  IF psi_score >= 0.2 THEN
    trigger_retraining_job(model_name, reason="PSI drift detected", psi=psi_score)
  END IF
  
  RETURN psi_score
END
```


## Key Functions with Formal Specifications

### Function 1: engineer_features()

```python
async def engineer_features(
    db_session: AsyncSession,
    batch_id: str,
    up_to_day: int,
    parameters: Optional[list[str]] = None,
    cache: Optional[Redis] = None
) -> FeatureVector
```

**Preconditions:**
- `db_session` is a valid AsyncSession connected to TimescaleDB
- `batch_id` exists in `batches` table and matches pattern `[A-Z]{3}-\d{4}-\d{3}`
- `up_to_day` is in range [1, 14]
- `parameters` is None or non-empty list of valid parameter names
- `process_data` table contains at least 10 data points per parameter for days 0 to `up_to_day`

**Postconditions:**
- Returns `FeatureVector` with all expected features for specified parameters and days
- All feature values are finite (no NaN, inf, or -inf)
- Feature vector is cached in Redis with key `features:{batch_id}:{up_to_day}` and TTL 3600 seconds
- If insufficient data exists, raises `InsufficientDataError` with details
- Feature names follow pattern `{param}_{stat}_day{N}` where stat ∈ {mean, std, slope, auc, cv, range, delta}

**Loop Invariants:**
- For each day iteration: all previously computed features remain finite
- For each parameter iteration: raw_data dictionary contains data for all processed parameters
- Feature dictionary size increases monotonically with each parameter-day combination

### Function 2: predict_titer()

```python
def predict_titer(
    model: xgboost.XGBRegressor,
    features: pd.DataFrame,
    return_confidence: bool = True
) -> dict[str, Any]
```

**Preconditions:**
- `model` is a trained XGBoost model loaded from MLflow
- `features` is a DataFrame with exactly 1 row
- `features` contains all columns in `model.feature_names_in_`
- All feature values are finite
- Model supports quantile regression if `return_confidence=True`

**Postconditions:**
- Returns dict with keys: `predicted_titer_g_l`, `confidence_interval_90`, `model_version`, `feature_importances`
- `predicted_titer_g_l` is in range [0.0, 20.0]
- If `return_confidence=True`, `confidence_interval_90` is tuple (lower, upper) where lower < upper
- `feature_importances` contains top 10 features sorted by absolute SHAP value
- No side effects on input `features` DataFrame

**Loop Invariants:** N/A (no loops in main logic)


### Function 3: forecast_viability()

```python
async def forecast_viability(
    model: torch.nn.Module,
    db_session: AsyncSession,
    batch_id: str,
    current_day: int,
    forecast_hours: int = 48
) -> dict[str, Any]
```

**Preconditions:**
- `model` is a trained PyTorch LSTM model loaded from MLflow
- `db_session` is a valid AsyncSession connected to TimescaleDB
- `batch_id` exists in `batches` table
- `current_day` is in range [1, 14]
- `forecast_hours` is in range [1, 48]
- `process_data` contains at least 24 hours of historical data for VCD, glucose, lactate, viability
- Model scaler is available in MLflow artifacts

**Postconditions:**
- Returns dict with keys: `forecast`, `alert_triggered`, `alert_time`, `model_version`, `forecast_horizon_hours`
- `forecast` is list of dicts with length equal to `forecast_hours`
- Each forecast dict contains: `hour`, `timestamp`, `viability_pct`
- All `viability_pct` values are in range [0.0, 100.0]
- `alert_triggered` is True if and only if any predicted viability < 80.0
- If `alert_triggered=True`, `alert_time` is the timestamp of first viability drop below 80%
- Model remains in eval mode after execution

**Loop Invariants:**
- For forecast generation loop: `current_sequence` always has shape (1, 24, 4)
- For alert check loop: `alert_triggered` remains False until first viability < 80% is found
- All viability predictions remain in valid range [0.0, 100.0] after clipping

### Function 4: calculate_psi()

```python
async def calculate_psi(
    mlflow_client: MlflowClient,
    db_session: AsyncSession,
    model_name: str,
    window_days: int = 30
) -> float
```

**Preconditions:**
- `mlflow_client` is authenticated and connected to MLflow tracking server
- `db_session` is a valid AsyncSession
- `model_name` is a valid model in MLflow Registry with stage "Production"
- `window_days` is in range [7, 90]
- Training distribution artifact exists in MLflow for the model
- At least 100 production predictions exist in `model_predictions` table for last `window_days`

**Postconditions:**
- Returns PSI score as float in range [0.0, ∞)
- PSI score is logged to MLflow as metric `{model_name}_psi`
- If PSI >= 0.2, retraining job is triggered via Celery
- No modifications to training distribution data
- Production distribution is computed using same binning strategy as training

**Loop Invariants:**
- For feature iteration: `total_weight` increases monotonically
- For bin iteration: `psi` accumulates non-negative contributions
- All percentage values remain in range [0.0, 1.0]


## Example Usage

### Example 1: Feature Engineering and Titer Prediction

```python
from src.modules.bioprocess.models.feature_engineering import FeatureEngineer
from src.modules.bioprocess.models.titer_predictor import TiterPredictor

# Initialize components
async with AsyncSession(engine) as session:
    feature_engineer = FeatureEngineer(db_session=session, cache=redis_client)
    titer_predictor = TiterPredictor(model_uri="models:/TiterPredictor/Production")
    
    # Engineer features for Day 7 prediction
    features = await feature_engineer.engineer_features(
        batch_id="BIO-2024-001",
        up_to_day=7,
        parameters=["pH", "DO", "temperature", "glucose", "lactate", "VCD", "titer", "viability"]
    )
    
    # Make prediction
    result = titer_predictor.predict(
        features=features.to_dataframe(),
        return_confidence=True
    )
    
    print(f"Predicted titer: {result['predicted_titer_g_l']:.2f} g/L")
    print(f"90% CI: [{result['confidence_interval_90'][0]:.2f}, {result['confidence_interval_90'][1]:.2f}]")
    print(f"Top features: {list(result['feature_importances'].keys())[:3]}")
```

### Example 2: Viability Trajectory Forecasting with Alert

```python
from src.modules.bioprocess.models.viability_trajectory import ViabilityTrajectoryModel

async with AsyncSession(engine) as session:
    viability_model = ViabilityTrajectoryModel(
        model_uri="models:/ViabilityTrajectory/Production"
    )
    
    # Forecast next 48 hours
    forecast = await viability_model.forecast(
        batch_id="BIO-2024-002",
        current_day=10,
        forecast_hours=48
    )
    
    if forecast["alert_triggered"]:
        print(f"⚠️ ALERT: Viability predicted to drop below 80% at {forecast['alert_time']}")
        print(f"Current time: Day 10, Alert in {(forecast['alert_time'] - datetime.now()).total_seconds() / 3600:.1f} hours")
    else:
        print("✓ Viability forecast looks healthy for next 48 hours")
    
    # Print hourly forecast
    for point in forecast["forecast"][:12]:  # First 12 hours
        print(f"Hour {point['hour']}: {point['viability_pct']:.1f}%")
```

### Example 3: Complete Workflow with Monitoring

```python
from src.modules.bioprocess.models.feature_engineering import FeatureEngineer
from src.modules.bioprocess.models.titer_predictor import TiterPredictor
from src.modules.bioprocess.models.model_monitor import ModelMonitor

async with AsyncSession(engine) as session:
    # Initialize components
    feature_engineer = FeatureEngineer(db_session=session, cache=redis_client)
    titer_predictor = TiterPredictor()
    monitor = ModelMonitor(db_session=session, mlflow_client=mlflow.tracking.MlflowClient())
    
    # Engineer features
    features = await feature_engineer.engineer_features(
        batch_id="BIO-2024-003",
        up_to_day=7
    )
    
    # Make prediction
    prediction = titer_predictor.predict(features.to_dataframe())
    
    # Log prediction for monitoring
    await monitor.log_prediction(
        model_name="TiterPredictor",
        features=features.to_dataframe(),
        prediction=prediction["predicted_titer_g_l"],
        batch_id="BIO-2024-003"
    )
    
    # Check for drift
    psi = await monitor.calculate_psi(
        model_name="TiterPredictor",
        window_days=30
    )
    
    if psi >= 0.2:
        print(f"⚠️ Model drift detected (PSI={psi:.3f}). Retraining triggered.")
    else:
        print(f"✓ Model performance stable (PSI={psi:.3f})")
```


### Example 4: Batch Training Pipeline with Optuna

```python
from src.modules.bioprocess.models.train_titer import train_titer_model
import optuna

# Define Optuna objective
def objective(trial):
    params = {
        "max_depth": trial.suggest_int("max_depth", 3, 10),
        "n_estimators": trial.suggest_int("n_estimators", 100, 500),
        "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.3),
        "subsample": trial.suggest_float("subsample", 0.6, 1.0),
        "colsample_bytree": trial.suggest_float("colsample_bytree", 0.6, 1.0)
    }
    
    # Train model with these hyperparameters
    metrics = train_titer_model(
        training_data_path="data/training_batches.csv",
        hyperparameters=params,
        mlflow_experiment="bioprocess/titer-predictor-tuning"
    )
    
    return metrics["validation_r2"]

# Run hyperparameter optimization
study = optuna.create_study(direction="maximize")
study.optimize(objective, n_trials=50)

print(f"Best R²: {study.best_value:.4f}")
print(f"Best params: {study.best_params}")

# Train final model with best params
final_metrics = train_titer_model(
    training_data_path="data/training_batches.csv",
    hyperparameters=study.best_params,
    mlflow_experiment="bioprocess/titer-predictor",
    register_model=True
)
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Feature Count Invariant

*For any* valid batch_id, up_to_day in [1, 14], and parameter list, the FeatureEngineer shall produce exactly (number_of_parameters × 7 × up_to_day) features, with each feature name following the pattern {param}_{stat}_day{N}.

**Validates: Requirements 1.1, 1.2**

### Property 2: Feature Finiteness

*For any* valid input to the FeatureEngineer, all computed feature values in the resulting FeatureVector shall be finite (not NaN, not infinity, not negative infinity).

**Validates: Requirements 1.3, 7.3**

### Property 3: Feature Cache Consistency

*For any* batch_id and up_to_day, calling engineer_features twice within the 1-hour cache TTL shall return identical feature values, and the second call shall be served from Redis_Cache.

**Validates: Requirements 1.4, 1.5, 1.8**

### Property 4: Titer Prediction Bounds

*For any* valid FeatureVector, the TiterPredictor shall return a predicted_titer_g_l value in the range [0.0, 20.0].

**Validates: Requirements 2.2, 9.3**

### Property 5: Confidence Interval Ordering

*For any* prediction that includes a confidence interval (TiterPredictor or DownstreamYieldModel), the lower bound shall be strictly less than the upper bound.

**Validates: Requirements 2.3, 5.2, 7.5**

### Property 6: SHAP Feature Importances Structure

*For any* valid prediction from the TiterPredictor, the returned feature_importances shall contain exactly 10 entries sorted by descending absolute SHAP value.

**Validates: Requirement 2.4**

### Property 7: Impurity Classification Threshold Consistency

*For any* set of predicted impurity values (HCP, aggregates, charge variants), the ImpurityClassifier shall classify as "accept" if and only if HCP < 100 ppm AND aggregates < 5% AND charge variants < 10%, and shall return a confidence score in [0.0, 1.0].

**Validates: Requirements 3.2, 3.3**

### Property 8: Viability Forecast Structure and Bounds

*For any* valid batch_id, current_day, and forecast_hours in [1, 48], the ViabilityTrajectoryModel shall return a forecast list with length equal to forecast_hours, where every viability_pct value is in the range [0.0, 100.0].

**Validates: Requirements 4.2, 4.3**

### Property 9: Viability Alert Consistency

*For any* viability forecast result, alert_triggered shall be true if and only if at least one predicted viability_pct is below 80.0, and when true, alert_time shall equal the timestamp of the first such prediction.

**Validates: Requirements 4.4, 4.5**

### Property 10: Downstream Yield Risk Classification

*For any* predicted chromatography yield, the DownstreamYieldModel shall classify risk_level as "low" when yield > 85%, "medium" when 70% ≤ yield ≤ 85%, and "high" when yield < 70%.

**Validates: Requirement 5.3**

### Property 11: PSI Non-Negativity

*For any* model_name and window_days in [7, 90], the ModelMonitor shall return a PSI score that is non-negative (≥ 0.0), computed as a weighted average of per-feature PSI values weighted by feature importance.

**Validates: Requirements 6.3, 6.7**

### Property 12: Input Validation Consistency

*For any* string input as batch_id, the FeatureEngineer shall accept it if and only if it matches the pattern [A-Z]{3}-\d{4}-\d{3}, and for any up_to_day value, shall accept it if and only if it is an integer in [1, 14].

**Validates: Requirements 7.1, 7.2**

### Property 13: Audit Log Completeness

*For any* prediction event, the system shall create an Audit_Log entry containing user_id, batch_id, model_name, model_version, prediction result in JSON format, raw input features, timestamp (UTC), and IP address.

**Validates: Requirements 10.1, 10.5, 10.6, 12.5**

### Property 14: Outlier Input Rejection

*For any* feature value that is NaN, infinity, or exceeds 5 standard deviations from the training distribution mean, the system shall reject the input before performing inference.

**Validates: Requirement 12.1**


## Error Handling

### Error Scenario 1: Insufficient Training Data

**Condition**: Training dataset has fewer than 50 batches or missing critical parameters
**Response**: 
- Raise `InsufficientDataError` with details about required vs available data
- Log error to MLflow with severity "critical"
- Do not proceed with model training
**Recovery**: 
- Wait for more batches to complete
- Use synthetic data augmentation if approved by quality team
- Fall back to baseline statistical model

### Error Scenario 2: Model Loading Failure

**Condition**: MLflow Registry is unavailable or model artifact is corrupted
**Response**:
- Catch `MlflowException` and log to application logs
- Return HTTP 503 Service Unavailable with retry-after header
- Set health check status to "degraded"
**Recovery**:
- Retry model loading with exponential backoff (3 attempts)
- Fall back to cached model version if available
- Alert DevOps team via PagerDuty if all retries fail

### Error Scenario 3: Feature Engineering Cache Miss with DB Unavailable

**Condition**: Redis cache miss occurs and TimescaleDB connection fails
**Response**:
- Catch `asyncpg.exceptions.ConnectionError`
- Return HTTP 503 with error message "Database temporarily unavailable"
- Log incident to audit_log when DB recovers
**Recovery**:
- Retry DB connection with exponential backoff (max 3 attempts, 1s, 2s, 4s)
- If all retries fail, return cached features from previous prediction if available
- Queue request for retry via Celery task

### Error Scenario 4: Prediction Out of Valid Range

**Condition**: Model predicts titer > 20 g/L or < 0 g/L (biologically impossible)
**Response**:
- Clip prediction to valid range [0, 20]
- Log warning to MLflow with prediction details
- Flag prediction as "clipped" in response metadata
- Increment Prometheus counter `predictions_clipped_total`
**Recovery**:
- Investigate model drift via PSI calculation
- Review training data for outliers
- Consider model retraining if clipping frequency > 5%

### Error Scenario 5: LSTM Gradient Explosion

**Condition**: During training, gradients exceed threshold (norm > 10)
**Response**:
- Apply gradient clipping with max_norm=5.0
- Log gradient norms to MLflow for monitoring
- Reduce learning rate by factor of 0.5
**Recovery**:
- Continue training with clipped gradients
- If explosion persists, restart training with lower initial learning rate
- Review LSTM architecture for stability issues

### Error Scenario 6: Drift Detection Triggers Retraining

**Condition**: PSI score exceeds 0.2 threshold
**Response**:
- Log drift event to audit_log with PSI score and affected features
- Trigger Celery task for model retraining
- Send notification to ML team via Slack webhook
- Continue serving predictions with current model
**Recovery**:
- Retraining job fetches latest data from TimescaleDB
- New model is trained and validated automatically
- If validation R² > current model R², promote to Production stage
- If validation fails, keep current model and alert ML team


## Testing Strategy

### Unit Testing Approach

**Scope**: Individual functions and classes in isolation

**Key Test Cases**:

1. **FeatureEngineer Tests**
   - Test feature computation correctness with synthetic time-series data
   - Test handling of missing data points (forward-fill, interpolation)
   - Test cache hit/miss behavior with mocked Redis
   - Test error handling for insufficient data
   - Test feature name generation follows expected pattern
   - Coverage target: 90%

2. **TiterPredictor Tests**
   - Test prediction with valid feature input
   - Test confidence interval computation
   - Test SHAP feature importance calculation
   - Test prediction clipping for out-of-range values
   - Test model loading from MLflow (mocked)
   - Coverage target: 85%

3. **ViabilityTrajectoryModel Tests**
   - Test LSTM forward pass with synthetic sequences
   - Test sequence normalization/denormalization
   - Test alert triggering logic
   - Test forecast length matches requested hours
   - Test viability bounds [0, 100]
   - Coverage target: 85%

4. **ModelMonitor Tests**
   - Test PSI calculation with known distributions
   - Test retraining trigger logic
   - Test prediction logging to database
   - Test handling of insufficient production data
   - Coverage target: 80%

**Test Fixtures**:
```python
@pytest.fixture
def synthetic_batch_data():
    """Generate synthetic process_data for testing."""
    return pd.DataFrame({
        'time': pd.date_range('2024-01-01', periods=168, freq='H'),
        'batch_id': ['BIO-2024-001'] * 168,
        'parameter_name': ['pH'] * 168,
        'parameter_value': np.random.normal(7.0, 0.1, 168)
    })

@pytest.fixture
def mock_xgboost_model():
    """Mock XGBoost model for testing."""
    model = MagicMock(spec=xgboost.XGBRegressor)
    model.predict.return_value = np.array([5.5])
    model.feature_names_in_ = [f"feature_{i}" for i in range(56)]
    return model
```

### Property-Based Testing Approach

**Property Test Library**: Hypothesis (Python)

**Key Properties to Test**:

1. **Feature Engineering Properties**
```python
from hypothesis import given, strategies as st

@given(
    up_to_day=st.integers(min_value=1, max_value=14),
    num_parameters=st.integers(min_value=1, max_value=8)
)
def test_feature_count_property(up_to_day, num_parameters):
    """Property: Feature count equals num_parameters × 7 × up_to_day."""
    features = engineer_features_sync(
        batch_id="TEST-2024-001",
        up_to_day=up_to_day,
        parameters=PARAMETERS[:num_parameters]
    )
    expected_count = num_parameters * 7 * up_to_day
    assert len(features.features) == expected_count
```

2. **Prediction Bounds Property**
```python
@given(
    features=st.lists(
        st.floats(min_value=-10, max_value=10, allow_nan=False),
        min_size=56,
        max_size=56
    )
)
def test_prediction_bounds_property(features):
    """Property: All predictions are in valid range [0, 20]."""
    feature_df = pd.DataFrame([features], columns=model.feature_names_in_)
    result = predict_titer(model, feature_df)
    assert 0.0 <= result["predicted_titer_g_l"] <= 20.0
```

3. **Viability Forecast Property**
```python
@given(
    forecast_hours=st.integers(min_value=1, max_value=48)
)
def test_forecast_length_property(forecast_hours):
    """Property: Forecast length equals requested hours."""
    result = forecast_viability_sync(
        batch_id="TEST-2024-001",
        current_day=7,
        forecast_hours=forecast_hours
    )
    assert len(result["forecast"]) == forecast_hours
    assert all(0 <= p["viability_pct"] <= 100 for p in result["forecast"])
```

4. **PSI Non-Negativity Property**
```python
@given(
    window_days=st.integers(min_value=7, max_value=90)
)
def test_psi_non_negative_property(window_days):
    """Property: PSI is always non-negative."""
    psi = calculate_psi_sync(
        model_name="TiterPredictor",
        window_days=window_days
    )
    assert psi >= 0.0
```

### Integration Testing Approach

**Scope**: End-to-end workflows with real database and MLflow

**Key Integration Tests**:

1. **Full Prediction Pipeline**
   - Seed test database with synthetic batch data
   - Train small XGBoost model on synthetic data
   - Register model in MLflow test tracking server
   - Execute full prediction workflow: feature engineering → prediction → monitoring
   - Assert prediction response matches schema
   - Assert audit_log entry created
   - Assert PSI calculation succeeds

2. **Model Training and Registration**
   - Generate synthetic training dataset (100 batches)
   - Execute training script with Optuna (5 trials)
   - Assert model registered in MLflow with correct tags
   - Assert validation R² > 0.7 (lower threshold for synthetic data)
   - Assert SHAP artifacts saved

3. **Viability Alert Workflow**
   - Seed database with batch showing viability decline
   - Execute viability forecast
   - Assert alert triggered correctly
   - Assert alert logged to audit_log
   - Assert notification sent (mocked Slack webhook)

4. **Drift Detection and Retraining**
   - Seed production predictions with drifted distribution
   - Execute PSI calculation
   - Assert PSI > 0.2 detected
   - Assert Celery retraining task queued (mocked)
   - Assert MLflow metric logged

**Test Environment Setup**:
```python
@pytest.fixture(scope="session")
def test_mlflow_server():
    """Start MLflow tracking server for integration tests."""
    server = subprocess.Popen([
        "mlflow", "server",
        "--backend-store-uri", "sqlite:///test_mlflow.db",
        "--default-artifact-root", "./test_artifacts",
        "--port", "5001"
    ])
    time.sleep(2)  # Wait for server startup
    yield "http://localhost:5001"
    server.terminate()
```

**Performance Benchmarks**:
- Feature engineering: < 2 seconds for 7-day features
- Titer prediction: < 500ms including SHAP computation
- Viability forecast (48h): < 1 second
- PSI calculation: < 5 seconds for 30-day window


## Performance Considerations

### Latency Requirements

**Target Latencies** (95th percentile):
- Feature engineering: < 2 seconds for 7-day window
- Titer prediction (single batch): < 500ms
- Viability forecast (48 hours): < 1 second
- Impurity classification: < 300ms
- PSI calculation: < 5 seconds for 30-day window

**Optimization Strategies**:

1. **Feature Caching**
   - Cache engineered features in Redis with 1-hour TTL
   - Cache key: `features:{batch_id}:{up_to_day}:{hash(parameters)}`
   - Reduces TimescaleDB query load by ~80% for repeated predictions
   - Estimated cache hit rate: 60-70% in production

2. **Model Caching**
   - Load models from MLflow once at application startup
   - Keep models in memory for entire application lifecycle
   - Reload only when new version promoted to Production stage
   - Reduces MLflow API calls from O(requests) to O(deployments)

3. **Batch Prediction**
   - Support batch prediction API for multiple batches in single request
   - Use XGBoost's native batch inference (10x faster than loop)
   - Parallelize feature engineering across batches using asyncio.gather()

4. **Database Query Optimization**
   - Use TimescaleDB time_bucket() for efficient aggregation
   - Leverage existing indexes: `idx_pd_batch_param_time`
   - Fetch only required columns (avoid SELECT *)
   - Use connection pooling (asyncpg pool size: 20)

5. **LSTM Inference Optimization**
   - Use PyTorch JIT compilation for 2-3x speedup
   - Batch multiple forecast requests when possible
   - Use GPU if available (fallback to CPU)
   - Quantize model to FP16 for 2x memory reduction

### Throughput Requirements

**Target Throughput**:
- Concurrent predictions: 100 requests/second
- Daily predictions: ~10,000 (assuming 100 active batches × 100 predictions/day)
- Training jobs: 1-2 per week per model (4-8 total)

**Scaling Strategy**:
- Horizontal scaling: Deploy 3-5 FastAPI instances behind load balancer
- Vertical scaling: 4 CPU cores, 8GB RAM per instance
- Database: TimescaleDB with 16GB RAM, SSD storage
- Redis: 4GB RAM, persistence disabled (cache only)
- MLflow: Separate instance with S3 artifact storage

### Memory Considerations

**Memory Footprint Estimates**:
- XGBoost model (TiterPredictor): ~50 MB
- Random Forest models (3× ImpurityClassifier): ~30 MB each
- LSTM model (ViabilityTrajectory): ~20 MB
- LightGBM model (DownstreamYield): ~40 MB
- Total model memory: ~200 MB
- Feature cache (Redis): ~500 MB for 1000 cached feature vectors
- Application overhead: ~300 MB

**Total per instance**: ~1 GB (well within 8 GB allocation)

### Storage Requirements

**MLflow Artifacts**:
- Model artifacts: ~200 MB per model version
- SHAP artifacts: ~10 MB per model
- Training data snapshots: ~100 MB per training run
- Estimated growth: ~500 MB per month

**TimescaleDB**:
- process_data: ~1 GB per 1000 batches (compressed)
- model_predictions table: ~100 MB per month
- Retention policy: 2 years for process_data, 1 year for predictions

**Redis Cache**:
- Feature vectors: ~500 KB each
- Max cache size: 4 GB (LRU eviction)
- Estimated entries: ~8000 feature vectors


## Security Considerations

### Model Security

**Threat Model**:
- **Adversarial Inputs**: Malicious feature values designed to manipulate predictions
- **Model Extraction**: Attempts to reverse-engineer model via API queries
- **Model Poisoning**: Injection of corrupted data into training pipeline
- **Unauthorized Access**: Access to MLflow Registry or model artifacts

**Mitigation Strategies**:

1. **Input Validation**
   - Validate all feature values are within expected ranges
   - Reject features with NaN, inf, or extreme outliers (>5σ from training distribution)
   - Rate limit prediction API: 100 requests/minute per user
   - Log suspicious input patterns to security audit log

2. **Model Access Control**
   - MLflow Registry requires authentication (OAuth2 + JWT)
   - Role-based access: `ml_engineer` (read/write), `api_service` (read-only)
   - Model artifacts encrypted at rest (S3 server-side encryption)
   - Audit all model downloads and promotions

3. **Training Data Integrity**
   - Verify SHA-256 checksums on all process_data before training
   - Reject training if >1% of data fails checksum validation
   - Log all training data sources to audit_log
   - Require manual approval for training on non-production data

4. **Prediction Logging**
   - Log all predictions to audit_log with user_id, ip_address, timestamp
   - Include feature hash to detect replay attacks
   - Retain prediction logs for 2 years per GMP requirements
   - Monitor for unusual prediction patterns (e.g., same features repeated)

### Data Privacy

**Sensitive Data**:
- Batch identifiers may contain product codes (PHI/PII risk: LOW)
- Process parameters are manufacturing data (not personal data)
- No patient data or clinical trial information in this module

**Privacy Controls**:
- Batch IDs anonymized in MLflow experiment names
- Feature data aggregated before logging (no raw time-series in MLflow)
- Access logs retained for 90 days, then anonymized
- GDPR compliance: Not applicable (no personal data processed)

### Compliance Requirements

**21 CFR Part 11 (Electronic Records)**:
- All predictions logged to immutable audit_log table
- Electronic signatures required for model promotion to Production
- Audit trail includes: user_id, timestamp, action, reason, ip_address
- No UPDATE or DELETE operations on audit_log (append-only)

**GMP Data Integrity (ALCOA+)**:
- Attributable: All predictions linked to user_id and batch_id
- Legible: Predictions stored in human-readable JSON format
- Contemporaneous: Timestamps recorded at prediction time (UTC)
- Original: Raw features preserved alongside predictions
- Accurate: Checksums verified on input data
- Complete: All prediction metadata captured
- Consistent: Predictions reproducible with same model version + features
- Enduring: Predictions retained for 2 years minimum
- Available: Predictions queryable via API with proper authentication

**Model Validation Documentation**:
- IQ (Installation Qualification): MLflow server deployment checklist
- OQ (Operational Qualification): Model training and prediction test cases
- PQ (Performance Qualification): Validation on held-out test set (R² > 0.85)
- Change control: All model updates require approval and validation


## Dependencies

### Python Libraries

**Core ML Libraries**:
- `xgboost >= 2.0.0` - Gradient boosting for TiterPredictor
- `scikit-learn >= 1.3.0` - Random Forest, preprocessing, metrics
- `torch >= 2.1.0` - PyTorch for LSTM ViabilityTrajectoryModel
- `lightgbm >= 4.0.0` - Gradient boosting for DownstreamYieldModel
- `shap >= 0.43.0` - Model explainability (SHAP values)
- `optuna >= 3.4.0` - Hyperparameter optimization

**MLOps & Tracking**:
- `mlflow >= 2.9.0` - Model tracking, registry, serving
- `prometheus-client >= 0.19.0` - Metrics export for monitoring

**Data Processing**:
- `pandas >= 2.1.0` - DataFrame operations
- `numpy >= 1.24.0` - Numerical computations
- `scipy >= 1.11.0` - Statistical functions

**Database & Caching**:
- `sqlalchemy >= 2.0.0` - ORM for TimescaleDB
- `asyncpg >= 0.29.0` - Async PostgreSQL driver
- `redis >= 5.0.0` - Feature caching

**Testing**:
- `pytest >= 7.4.0` - Test framework
- `pytest-asyncio >= 0.21.0` - Async test support
- `hypothesis >= 6.92.0` - Property-based testing
- `pytest-cov >= 4.1.0` - Coverage reporting

### External Services

**MLflow Tracking Server**:
- Version: 2.9+
- Backend: PostgreSQL (metadata) + S3 (artifacts)
- Endpoint: `http://mlflow:5000` (internal) or `https://mlflow.bioprosense.com` (production)
- Authentication: OAuth2 with JWT tokens

**TimescaleDB**:
- Version: PostgreSQL 15 + TimescaleDB 2.13
- Tables: `batches`, `process_data` (hypertable), `model_predictions`
- Connection pool: 20 connections per application instance
- Retention: 2 years for process_data

**Redis Cache**:
- Version: 7.2+
- Mode: Standalone (no persistence required)
- Max memory: 4 GB with LRU eviction
- Use case: Feature vector caching only

**Celery + RabbitMQ** (for async tasks):
- Celery: 5.3+
- RabbitMQ: 3.12+
- Tasks: Model retraining, batch predictions, drift detection

### Integration Points

**M1.1 Data Ingestion**:
- Consumes: `process_data` table populated by Kafka consumer
- Dependency: Requires at least 10 data points per parameter per day
- Contract: Data must have valid checksums

**M1.2 Batch Analytics**:
- Consumes: `BatchAnalyzer` for feature context (optional)
- Dependency: Golden batch identification for reference comparisons
- Contract: Batch must have `quality_status = 'released'` for training

**M1.5 API Endpoints**:
- Provides: Prediction functions called by FastAPI endpoints
- Contract: All predictions return standardized `PredictionResult` schema
- Latency SLA: < 500ms for single prediction

**Audit System**:
- Logs to: `audit_log` table via `AuditLogger`
- Events: `model_prediction`, `model_training`, `model_promotion`, `drift_detected`
- Retention: 2 years minimum per GMP requirements

### File Structure

```
src/modules/bioprocess/models/
├── __init__.py
├── feature_engineering.py          # FeatureEngineer class
├── titer_predictor.py              # TiterPredictor class
├── impurity_classifier.py          # ImpurityClassifier class
├── viability_trajectory.py         # ViabilityTrajectoryModel class
├── downstream_yield.py             # DownstreamYieldModel class
├── model_monitor.py                # ModelMonitor class
├── train_titer.py                  # Training script for TiterPredictor
├── train_impurity.py               # Training script for ImpurityClassifier
├── train_viability.py              # Training script for ViabilityTrajectory
├── train_downstream.py             # Training script for DownstreamYield
├── optuna_tuning.py                # Hyperparameter tuning utilities
├── configs/
│   ├── titer_predictor.yaml        # Default hyperparameters
│   ├── impurity_classifier.yaml
│   ├── viability_trajectory.yaml
│   └── downstream_yield.yaml
└── utils/
    ├── feature_utils.py            # Feature computation helpers
    ├── model_utils.py              # Model loading/saving helpers
    └── metrics.py                  # Custom metrics (PSI, etc.)

tests/unit/
├── test_feature_engineering.py
├── test_titer_predictor.py
├── test_impurity_classifier.py
├── test_viability_trajectory.py
├── test_downstream_yield.py
└── test_model_monitor.py

tests/integration/
├── test_prediction_pipeline.py
├── test_model_training.py
├── test_drift_detection.py
└── test_mlflow_integration.py

tests/property/
├── test_feature_properties.py
├── test_prediction_properties.py
└── test_psi_properties.py
```

### Configuration Files

**MLflow Experiment Configuration** (`configs/mlflow_experiments.yaml`):
```yaml
experiments:
  titer_predictor:
    name: "bioprocess/titer-predictor"
    artifact_location: "s3://mlflow-artifacts/titer-predictor"
    tags:
      model_type: "xgboost"
      target: "final_titer_g_l"
  
  impurity_classifier:
    name: "bioprocess/impurity-classifier"
    artifact_location: "s3://mlflow-artifacts/impurity-classifier"
    tags:
      model_type: "random_forest"
      target: "quality_classification"
  
  viability_trajectory:
    name: "bioprocess/viability-trajectory"
    artifact_location: "s3://mlflow-artifacts/viability-trajectory"
    tags:
      model_type: "lstm"
      target: "viability_forecast"
  
  downstream_yield:
    name: "bioprocess/downstream-yield"
    artifact_location: "s3://mlflow-artifacts/downstream-yield"
    tags:
      model_type: "lightgbm"
      target: "chromatography_yield"
```

**Model Monitoring Configuration** (`configs/monitoring.yaml`):
```yaml
monitoring:
  psi_threshold: 0.2
  psi_window_days: 30
  psi_calculation_frequency: "daily"
  
  retraining:
    trigger_on_psi: true
    min_new_batches: 20
    validation_threshold:
      titer_predictor: 0.85  # R²
      impurity_classifier: 0.90  # Accuracy
      viability_trajectory: 0.80  # R²
      downstream_yield: 0.75  # R²
  
  alerts:
    slack_webhook: "${SLACK_WEBHOOK_URL}"
    email_recipients:
      - "ml-team@bioprosense.com"
      - "devops@bioprosense.com"
```
