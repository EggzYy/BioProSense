"""Predictive Models module (M1.3) for BioproSense.

Provides ML-based quality prediction capabilities:
- TiterPredictor: XGBoost-based final titer prediction
- ImpurityClassifier: Random Forest impurity classification
- ViabilityTrajectoryModel: LSTM viability trajectory forecasting
- DownstreamYieldModel: LightGBM chromatography yield prediction
- FeatureEngineer: Time-series to ML feature transformation
- ModelMonitor: Drift detection via PSI
"""

# Model classes will be exported here as they are implemented.
from .titer_predictor import TiterPredictor
from .impurity_classifier import ImpurityClassifier
from .viability_trajectory import ViabilityTrajectoryModel
from .downstream_yield import DownstreamYieldModel
from .feature_engineering import FeatureEngineer
from .model_monitor import ModelMonitor

__all__ = [
    "TiterPredictor",
    "ImpurityClassifier",
    "ViabilityTrajectoryModel",
    "DownstreamYieldModel",
    "FeatureEngineer",
    "ModelMonitor",
]
