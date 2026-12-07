from typing import Any


class ClawstackAPIError(Exception):
    """The API answered with an error status."""

    def __init__(self, status: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.details = details


class ExecutionFailedError(Exception):
    """Raised by ``Client.executions.wait(..., raise_on_failure=True)``."""

    def __init__(self, execution: Any) -> None:
        super().__init__(
            f"Execution {execution.id} ended as {execution.status}: {execution.error_message}"
        )
        self.execution = execution
