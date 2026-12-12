"""Structured errors. Every error carries a stable machine code, an HTTP status and details."""


class FactoryError(Exception):
    code = "factory_error"
    status = 500

    def __init__(self, message: str, **details):
        super().__init__(message)
        self.message = message
        self.details = details

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "details": self.details}


class NotFound(FactoryError):
    code, status = "not_found", 404


class InvalidRequest(FactoryError):
    code, status = "invalid_request", 422


class InvalidTransition(FactoryError):
    code, status = "invalid_transition", 409


class PolicyViolation(FactoryError):
    code, status = "policy_violation", 403


class InstanceLocked(FactoryError):
    code, status = "instance_locked", 409


class NoModelAvailable(FactoryError):
    """No permitted, configured, non-cooling-down model fits this request. Needs config, not retries."""
    code, status = "no_model_available", 503


class BudgetExhausted(FactoryError):
    """A token budget would be exceeded. Needs an operator decision (raise the budget), not retries."""
    code, status = "budget_exhausted", 409


class ProvidersFailed(FactoryError):
    code, status = "providers_failed", 502


class InvalidAgentOutput(FactoryError):
    code, status = "invalid_agent_output", 502


class PhaseBlocked(FactoryError):
    code, status = "phase_blocked", 409


class PhaseFailed(FactoryError):
    code, status = "phase_failed", 500
