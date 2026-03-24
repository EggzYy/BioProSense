"""Synthetic data generation module for BioProSense Platform.

Provides realistic bioprocess manufacturing data generation for E2E testing,
ML model training, user demonstrations, and development workflows.
"""

from src.modules.bioprocess.synthetic.exceptions import (
    GenerationError,
    PersistenceError,
    ScenarioNotFoundError,
    ValidationError,
)
from src.modules.bioprocess.synthetic.generator import (
    SyntheticDataGenerator,
    compute_quality_outcomes,
)
from src.modules.bioprocess.synthetic.lims import (
    LIMSDataGenerator,
    LIMSDataSet,
    LIMSSample,
)
from src.modules.bioprocess.synthetic.models import (
    BatchConfig,
    GeneratedBatch,
    ParameterSpec,
)
from src.modules.bioprocess.synthetic.persistence import DatabasePersister
from src.modules.bioprocess.synthetic.streaming import StreamingManager, WebSocketEmitter
from src.modules.bioprocess.synthetic.scenarios import (
    ScenarioDefinition,
    ScenarioEngine,
    ScenarioType,
)
from src.modules.bioprocess.synthetic.statistical import (
    PopulationValidationResult,
    StatisticalValidator,
    ValidationResult,
)

__all__ = [
    "BatchConfig",
    "DatabasePersister",
    "GeneratedBatch",
    "GenerationError",
    "LIMSDataGenerator",
    "LIMSDataSet",
    "LIMSSample",
    "ParameterSpec",
    "PersistenceError",
    "PopulationValidationResult",
    "ScenarioDefinition",
    "ScenarioEngine",
    "ScenarioNotFoundError",
    "ScenarioType",
    "StatisticalValidator",
    "StreamingManager",
    "SyntheticDataGenerator",
    "ValidationError",
    "ValidationResult",
    "WebSocketEmitter",
    "compute_quality_outcomes",
]
