from llm.types import LLMResponseSchema

SQL_GENERATION_RESPONSE_SCHEMA = LLMResponseSchema(
    name="sql_generation_response",
    schema={
        "type": "object",
        "properties": {
            "result": {
                "anyOf": [
                    {
                        "type": "object",
                        "properties": {
                            "sql": {"type": "string"},
                            "explanation": {"type": "string"},
                        },
                        "required": ["sql", "explanation"],
                        "additionalProperties": False,
                    },
                    {
                        "type": "object",
                        "properties": {
                            "clarification": {"type": "string"},
                        },
                        "required": ["clarification"],
                        "additionalProperties": False,
                    },
                    {
                        "type": "object",
                        "properties": {
                            "cannot_answer": {
                                "type": "boolean",
                                "enum": [True],
                            },
                            "message": {"type": "string"},
                        },
                        "required": ["cannot_answer", "message"],
                        "additionalProperties": False,
                    },
                ],
            },
        },
        "required": ["result"],
        "additionalProperties": False,
    },
)
