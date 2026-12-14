from dataclasses import dataclass


@dataclass(frozen=True)
class LLMMessage:
    """A message exchanged with a language model."""

    role: str
    content: str


@dataclass(frozen=True)
class LLMUsage:
    """Usage metadata for one language model call."""

    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


@dataclass(frozen=True)
class LLMResponse:
    """A response returned by a language model provider."""

    content: str
    usage: LLMUsage


@dataclass(frozen=True)
class LLMResponseSchema:
    """JSON schema describing the expected language model response."""

    name: str
    schema: dict[str, object]
