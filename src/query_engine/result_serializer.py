import json
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from query_engine.types import QueryExecutionResult

MAX_PREVIEW_ROWS = 20
MAX_PREVIEW_BYTES = 4096


def _serialize_value(value: object) -> object:
    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, (datetime, date, time)):
        return value.isoformat()

    if isinstance(value, UUID):
        return str(value)

    raise TypeError(f"Unsupported result value type: {type(value).__name__}")


def _encode_json(value: object) -> str:
    return json.dumps(
        value,
        default=_serialize_value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def _build_result_preview(
    result: QueryExecutionResult,
) -> dict[str, object] | None:
    """Build a bounded, JSON-compatible preview of a query result."""
    rows: list[list[object]] = []

    preview = {
        "columns": list(result.columns),
        "rows": rows,
        "row_count": len(result.rows),
        "truncated": True,
    }

    if len(_encode_json(preview).encode("utf-8")) > MAX_PREVIEW_BYTES:
        return None

    for row in result.rows[:MAX_PREVIEW_ROWS]:
        try:
            serialized_row = json.loads(_encode_json(row))
        except (TypeError, ValueError, OverflowError):
            break

        rows.append(serialized_row)

        if len(_encode_json(preview).encode("utf-8")) > MAX_PREVIEW_BYTES:
            rows.pop()
            break

    if result.rows and not rows:
        return None

    preview["truncated"] = len(rows) < len(result.rows)

    if len(_encode_json(preview).encode("utf-8")) > MAX_PREVIEW_BYTES:
        return None

    return preview


def serialize_result_preview(
    result: QueryExecutionResult,
) -> dict[str, object] | None:
    """Build an optional result preview without disrupting query completion."""
    try:
        return _build_result_preview(result)
    except (
        TypeError,
        ValueError,
        OverflowError,
        RecursionError,
    ):
        return None
