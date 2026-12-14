from enum import StrEnum


class SQLGenerationErrorReason(StrEnum):
    """Technical reasons for SQL generation response failures."""

    UNKNOWN = "unknown"
    EMPTY_RESPONSE = "empty_response"
    INVALID_JSON = "invalid_json"
    INVALID_PAYLOAD_TYPE = "invalid_payload_type"
    INVALID_CLARIFICATION = "invalid_clarification"
    INVALID_CANNOT_ANSWER = "invalid_cannot_answer"
    MISSING_REQUIRED_FIELDS = "missing_required_fields"
    INVALID_FIELD_TYPE = "invalid_field_type"
    INVALID_RESPONSE_STRUCTURE = "invalid_response_structure"


class SQLGenerationError(Exception):
    """Raised when a generated SQL response cannot be interpreted."""

    def __init__(
        self,
        message: str,
        *,
        reason: SQLGenerationErrorReason = SQLGenerationErrorReason.UNKNOWN,
    ) -> None:
        super().__init__(message)
        self.reason = reason


class SQLValidationError(Exception):
    """Raised when generated SQL fails validation."""


class ResultValidationError(Exception):
    """Raised when a query execution result fails validation."""


class QueryExecutionError(Exception):
    """Raised when a SQL query cannot be executed."""


class DataSourcePermissionError(QueryExecutionError):
    """Raised when the data source permissions prevent query execution."""


class QueryTimeoutError(QueryExecutionError):
    """Raised when a SQL query exceeds its execution timeout."""


class DataSourceConnectionError(QueryExecutionError):
    """Raised when the data source connection cannot be established."""
