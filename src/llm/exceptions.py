class LLMResponseError(Exception):
    """Base exception for unusable language model responses."""


class LLMRefusalError(LLMResponseError):
    """Raised when the language model refuses to answer."""


class LLMIncompleteResponseError(LLMResponseError):
    """Raised when the language model response is incomplete."""


class LLMUnexpectedStatusError(LLMResponseError):
    """Raised when the provider returns an unexpected response status."""


class LLMEmptyResponseError(LLMResponseError):
    """Raised when the language model returns no usable text."""
