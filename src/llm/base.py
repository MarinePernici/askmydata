from abc import ABC, abstractmethod

from llm.types import (
    LLMMessage,
    LLMResponse,
    LLMResponseSchema,
)


class LLMProvider(ABC):
    """Abstract interface for interacting with a language model."""

    @abstractmethod
    def generate(
        self,
        messages: list[LLMMessage],
        *,
        response_schema: LLMResponseSchema | None = None,
    ) -> LLMResponse:
        """Generate a response from a sequence of messages."""
        raise NotImplementedError
