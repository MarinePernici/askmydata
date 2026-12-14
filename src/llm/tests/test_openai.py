import unittest
from types import SimpleNamespace

from llm.exceptions import (
    LLMEmptyResponseError,
    LLMIncompleteResponseError,
    LLMRefusalError,
    LLMUnexpectedStatusError,
)
from llm.openai import OpenAIProvider
from llm.types import LLMMessage, LLMResponseSchema


class FakeResponses:
    def __init__(self):
        self.last_request = None

    def create(self, **kwargs):
        self.last_request = kwargs

        return SimpleNamespace(
            output_text="SELECT COUNT(*) FROM sales.orders;",
            model="gpt-6-luna",
            usage=SimpleNamespace(
                input_tokens=120,
                output_tokens=30,
            ),
            status="completed",
            output=[],
        )


class FakeOpenAIClient:
    def __init__(self):
        self.responses = FakeResponses()


class OpenAIProviderTests(unittest.TestCase):
    def test_generate_returns_llm_response(self):
        provider = OpenAIProvider(
            api_key="test-key",
            model="gpt-6-luna",
            client=FakeOpenAIClient(),
        )

        response = provider.generate(
            [
                LLMMessage(
                    role="user",
                    content="How many orders are there?",
                )
            ]
        )

        self.assertEqual(
            response.content,
            "SELECT COUNT(*) FROM sales.orders;",
        )
        self.assertEqual(response.usage.model, "gpt-6-luna")
        self.assertEqual(response.usage.prompt_tokens, 120)
        self.assertEqual(response.usage.completion_tokens, 30)

    def test_generate_sends_messages_and_model_to_openai(self):
        client = FakeOpenAIClient()

        provider = OpenAIProvider(
            api_key="test-key",
            model="gpt-6-luna",
            client=client,
        )

        provider.generate(
            [
                LLMMessage(
                    role="system",
                    content="Generate read-only PostgreSQL.",
                ),
                LLMMessage(
                    role="user",
                    content="How many orders are there?",
                ),
            ]
        )

        self.assertEqual(
            client.responses.last_request,
            {
                "model": "gpt-6-luna",
                "input": [
                    {
                        "role": "system",
                        "content": "Generate read-only PostgreSQL.",
                    },
                    {
                        "role": "user",
                        "content": "How many orders are there?",
                    },
                ],
            },
        )

    def test_generate_handles_missing_usage(self):
        client = FakeOpenAIClient()
        client.responses.create = lambda **kwargs: SimpleNamespace(
            output_text="SELECT 1;",
            model="gpt-6-luna",
            usage=None,
            status="completed",
            output=[],
        )

        provider = OpenAIProvider(
            api_key="test-key",
            model="gpt-6-luna",
            client=client,
        )

        response = provider.generate(
            [
                LLMMessage(
                    role="user",
                    content="Test",
                )
            ]
        )

        self.assertEqual(response.usage.model, "gpt-6-luna")
        self.assertIsNone(response.usage.prompt_tokens)
        self.assertIsNone(response.usage.completion_tokens)

    def test_generate_sends_response_schema_to_openai(self):
        client = FakeOpenAIClient()

        provider = OpenAIProvider(
            api_key="test-key",
            model="gpt-6-luna",
            client=client,
        )

        schema = LLMResponseSchema(
            name="clarification",
            schema={
                "type": "object",
                "properties": {
                    "clarification": {"type": "string"},
                },
                "required": ["clarification"],
                "additionalProperties": False,
            },
        )

        provider.generate(
            [
                LLMMessage(
                    role="user",
                    content="Which channel is the best?",
                ),
            ],
            response_schema=schema,
        )

        self.assertEqual(
            client.responses.last_request,
            {
                "model": "gpt-6-luna",
                "input": [
                    {
                        "role": "user",
                        "content": "Which channel is the best?",
                    },
                ],
                "text": {
                    "format": {
                        "type": "json_schema",
                        "name": "clarification",
                        "strict": True,
                        "schema": schema.schema,
                    },
                },
            },
        )

    def test_generate_returns_structured_response_content(self):
        client = FakeOpenAIClient()

        content = '{"clarification":"Which metric should be used?"}'

        client.responses.create = lambda **kwargs: SimpleNamespace(
            output_text=content,
            model="gpt-6-luna",
            usage=SimpleNamespace(
                input_tokens=100,
                output_tokens=15,
            ),
            status="completed",
            output=[],
        )

        provider = OpenAIProvider(
            api_key="test-key",
            model="gpt-6-luna",
            client=client,
        )

        schema = LLMResponseSchema(
            name="clarification",
            schema={
                "type": "object",
                "properties": {
                    "clarification": {"type": "string"},
                },
                "required": ["clarification"],
                "additionalProperties": False,
            },
        )

        response = provider.generate(
            [
                LLMMessage(
                    role="user",
                    content="Which channel is the best?",
                ),
            ],
            response_schema=schema,
        )

        self.assertEqual(response.content, content)
        self.assertEqual(response.usage.model, "gpt-6-luna")
        self.assertEqual(response.usage.prompt_tokens, 100)
        self.assertEqual(response.usage.completion_tokens, 15)

    def test_generate_rejects_incomplete_response(self):
        client = FakeOpenAIClient()
        client.responses.create = lambda **kwargs: SimpleNamespace(
            status="incomplete",
            output=[],
            output_text='{"sql": "SELECT',
            incomplete_details=SimpleNamespace(
                reason="max_output_tokens",
            ),
        )

        provider = OpenAIProvider(
            api_key="test-key",
            model="gpt-6-luna",
            client=client,
        )

        with self.assertRaises(LLMIncompleteResponseError):
            provider.generate([LLMMessage(role="user", content="Test")])

    def test_generate_rejects_unexpected_response_status(self):
        for status in (
            "failed",
            "cancelled",
            "queued",
            "in_progress",
            None,
        ):
            with self.subTest(status=status):
                client = FakeOpenAIClient()
                client.responses.create = lambda status=status, **kwargs: (
                    SimpleNamespace(
                        status=status,
                        output=[],
                        output_text="",
                    )
                )

                provider = OpenAIProvider(
                    api_key="test-key",
                    model="gpt-6-luna",
                    client=client,
                )

                with self.assertRaises(LLMUnexpectedStatusError):
                    provider.generate([LLMMessage(role="user", content="Test")])

    def test_generate_rejects_model_refusal(self):
        refusal_text = "Sensitive refusal content."

        client = FakeOpenAIClient()
        client.responses.create = lambda **kwargs: SimpleNamespace(
            status="completed",
            output=[
                SimpleNamespace(
                    type="message",
                    content=[
                        SimpleNamespace(
                            type="refusal",
                            refusal=refusal_text,
                        ),
                    ],
                ),
            ],
            output_text="",
        )

        provider = OpenAIProvider(
            api_key="test-key",
            model="gpt-6-luna",
            client=client,
        )

        with self.assertRaises(LLMRefusalError) as context:
            provider.generate([LLMMessage(role="user", content="Test")])

        self.assertNotIn(
            refusal_text,
            str(context.exception),
        )

    def test_generate_rejects_empty_response(self):
        for content in ("", "   ", "\n\t", None, 123):
            with self.subTest(content=content):
                client = FakeOpenAIClient()
                client.responses.create = lambda content=content, **kwargs: (
                    SimpleNamespace(
                        status="completed",
                        output=[],
                        output_text=content,
                    )
                )

                provider = OpenAIProvider(
                    api_key="test-key",
                    model="gpt-6-luna",
                    client=client,
                )

                with self.assertRaises(LLMEmptyResponseError):
                    provider.generate([LLMMessage(role="user", content="Test")])

    def test_generate_handles_non_message_output_items(self):
        content = "The total number of orders is 42."

        client = FakeOpenAIClient()
        client.responses.create = lambda **kwargs: SimpleNamespace(
            status="completed",
            output=[
                SimpleNamespace(
                    type="reasoning",
                ),
                SimpleNamespace(
                    type="message",
                    content=[
                        SimpleNamespace(
                            type="output_text",
                            text=content,
                        ),
                    ],
                ),
            ],
            output_text=content,
            model="gpt-6-luna",
            usage=SimpleNamespace(
                input_tokens=100,
                output_tokens=20,
            ),
        )

        provider = OpenAIProvider(
            api_key="test-key",
            model="gpt-6-luna",
            client=client,
        )

        response = provider.generate([LLMMessage(role="user", content="Test")])

        self.assertEqual(response.content, content)
        self.assertEqual(response.usage.prompt_tokens, 100)
        self.assertEqual(response.usage.completion_tokens, 20)
