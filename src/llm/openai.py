from openai import OpenAI

from llm.base import LLMProvider
from llm.exceptions import (
    LLMEmptyResponseError,
    LLMIncompleteResponseError,
    LLMRefusalError,
    LLMUnexpectedStatusError,
)
from llm.types import (
    LLMMessage,
    LLMResponse,
    LLMResponseSchema,
    LLMUsage,
)


class OpenAIProvider(LLMProvider):
    """LLM provider backed by the OpenAI API."""

    def __init__(
        self,
        api_key: str,
        model: str,
        client: OpenAI | None = None,
    ) -> None:
        self._model = model
        self._client = client or OpenAI(api_key=api_key)

    def generate(
        self,
        messages: list[LLMMessage],
        *,
        response_schema: LLMResponseSchema | None = None,
    ) -> LLMResponse:
        """Generate a response using the configured OpenAI model."""
        request = {
            "model": self._model,
            "input": [
                {
                    "role": message.role,
                    "content": message.content,
                }
                for message in messages
            ],
        }

        if response_schema is not None:
            request["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": response_schema.name,
                    "strict": True,
                    "schema": response_schema.schema,
                },
            }

        response = self._client.responses.create(**request)

        if response.status == "incomplete":
            raise LLMIncompleteResponseError(
                "The language model returned an incomplete response."
            )

        if response.status != "completed":
            raise LLMUnexpectedStatusError(
                "The language model returned an unexpected response status."
            )

        for item in response.output:
            if item.type != "message":
                continue

            for content in item.content:
                if content.type == "refusal":
                    raise LLMRefusalError("The language model refused to answer.")

        output_text = response.output_text

        if not isinstance(output_text, str) or not output_text.strip():
            raise LLMEmptyResponseError("The language model returned no usable text.")

        return LLMResponse(
            content=output_text,
            usage=LLMUsage(
                model=response.model,
                prompt_tokens=response.usage.input_tokens if response.usage else None,
                completion_tokens=response.usage.output_tokens
                if response.usage
                else None,
            ),
        )
