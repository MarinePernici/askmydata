from config.observability import set_span_attribute, traced_llm_call
from llm.base import LLMProvider
from llm.types import LLMMessage
from query_engine.types import (
    AnswerGenerationResult,
    QueryExecutionResult,
)


class AnswerGenerator:
    """Generate a natural-language answer from a query execution result."""

    def __init__(self, provider: LLMProvider) -> None:
        self._provider = provider

    def generate(
        self,
        question: str,
        sql: str,
        result: QueryExecutionResult,
    ) -> AnswerGenerationResult:
        messages = [
            LLMMessage(
                role="system",
                content=(
                    "You generate concise natural-language answers from SQL "
                    "query results.\n\n"
                    "Rules:\n"
                    "- Base the answer only on the provided query result.\n"
                    "- Do not invent facts that are not present in the result.\n"
                    "- If the result is empty, clearly state that no matching "
                    "data was found.\n"
                    "- Answer in the same language as the user's question.\n"
                    "- Do not expose implementation details unless they are "
                    "needed to answer the question.\n"
                    "- Do not add currencies, currency symbols, measurement units, or "
                    "other qualifiers unless they are explicitly established by the "
                    "question, SQL query, or query results.\n"
                    "- Determine the response language from the user's question, "
                    "not from SQL identifiers or the language of the query results.\n"
                    "- Return plain text only. Do not use Markdown formatting, "
                    "including bold text, italics, headings, tables, or code blocks.\n"
                    "- Use simple numbered lists or plain-text bullet lists when "
                    "they improve readability.\n\n"
                    f"SQL:\n{sql}\n\n"
                    f"Columns:\n{result.columns}\n\n"
                    f"Rows:\n{result.rows}"
                ),
            ),
            LLMMessage(
                role="user",
                content=question,
            ),
        ]

        with traced_llm_call("answer_generation") as span:
            response = self._provider.generate(messages)
            set_span_attribute(
                span,
                "llm.model",
                response.usage.model,
            )

        return AnswerGenerationResult(
            answer=response.content,
            usage=response.usage,
        )
