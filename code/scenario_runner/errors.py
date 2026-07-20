class ScenarioRunnerError(Exception):
    """Base error for a user-facing runner failure."""


class ScenarioValidationError(ScenarioRunnerError):
    """Raised when a scenario does not match the supported DSL."""


class AdapterError(ScenarioRunnerError):
    """Raised when an adapter cannot execute a requested operation."""


class StepExecutionError(ScenarioRunnerError):
    """Raised when a scenario step fails."""


class AssertionFailure(StepExecutionError):
    """Raised when a scenario assertion is not satisfied."""
