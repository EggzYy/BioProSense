"""Custom exception classes for the Synthetic Data Generation module.

These exceptions provide specific error handling for synthetic data operations
with context information for debugging and user feedback.
"""


class ValidationError(Exception):
    """Raised when synthetic data configuration or generated data fails validation."""

    def __init__(self, message: str, field: str | None = None):
        self.field = field
        detail = f"Validation error on '{field}': {message}" if field else message
        super().__init__(detail)


class GenerationError(Exception):
    """Raised when synthetic data generation fails."""

    def __init__(self, message: str, seed: int | None = None):
        self.seed = seed
        detail = f"{message} (seed={seed})" if seed is not None else message
        super().__init__(detail)


class PersistenceError(Exception):
    """Raised when database persistence of synthetic data fails."""

    def __init__(self, message: str, batch_id: str | None = None):
        self.batch_id = batch_id
        detail = f"{message} [batch_id={batch_id}]" if batch_id else message
        super().__init__(detail)


class ScenarioNotFoundError(Exception):
    """Raised when a requested scenario template does not exist."""

    def __init__(self, scenario: str, available: list[str] | None = None):
        self.scenario = scenario
        self.available = available or []
        detail = f"Scenario '{scenario}' not found"
        if self.available:
            detail += f". Available: {', '.join(self.available)}"
        super().__init__(detail)
