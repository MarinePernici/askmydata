import json
from datetime import UTC, date, datetime, time
from decimal import Decimal
from unittest import TestCase
from uuid import UUID

from query_engine.result_serializer import (
    MAX_PREVIEW_BYTES,
    MAX_PREVIEW_ROWS,
    serialize_result_preview,
)
from query_engine.types import QueryExecutionResult


class ResultSerializerTests(TestCase):
    def test_preserves_original_values(self):
        result = QueryExecutionResult(
            columns=("category", "revenue"),
            rows=(
                ("health_beauty", Decimal("1233131.72")),
                ("watches_gifts", Decimal("1166176.98")),
            ),
        )

        preview = serialize_result_preview(result)

        self.assertEqual(
            preview,
            {
                "columns": ["category", "revenue"],
                "rows": [
                    ["health_beauty", "1233131.72"],
                    ["watches_gifts", "1166176.98"],
                ],
                "row_count": 2,
                "truncated": False,
            },
        )

    def test_serializes_supported_value_types(self):
        identifier = UUID("12345678-1234-5678-1234-567812345678")

        result = QueryExecutionResult(
            columns=(
                "decimal",
                "date",
                "datetime",
                "time",
                "uuid",
                "null",
                "boolean",
                "integer",
                "float",
            ),
            rows=(
                (
                    Decimal("123.4567890123456789"),
                    date(2026, 12, 9),
                    datetime(2026, 12, 9, 10, 30, tzinfo=UTC),
                    time(10, 30),
                    identifier,
                    None,
                    True,
                    42,
                    1.5,
                ),
            ),
        )

        preview = serialize_result_preview(result)

        self.assertEqual(
            preview["rows"],
            [
                [
                    "123.4567890123456789",
                    "2026-12-09",
                    "2026-12-09T10:30:00+00:00",
                    "10:30:00",
                    str(identifier),
                    None,
                    True,
                    42,
                    1.5,
                ]
            ],
        )

    def test_limits_number_of_rows(self):
        result = QueryExecutionResult(
            columns=("id",),
            rows=tuple((i,) for i in range(100)),
        )

        preview = serialize_result_preview(result)

        self.assertEqual(len(preview["rows"]), MAX_PREVIEW_ROWS)
        self.assertEqual(preview["row_count"], 100)
        self.assertTrue(preview["truncated"])
        self.assertEqual(
            preview["rows"],
            [[i] for i in range(MAX_PREVIEW_ROWS)],
        )

    def test_limits_serialized_size(self):
        value = "a" * 1000

        result = QueryExecutionResult(
            columns=("description",),
            rows=tuple((value,) for _ in range(10)),
        )

        preview = serialize_result_preview(result)

        encoded = json.dumps(
            preview,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

        self.assertLessEqual(len(encoded), MAX_PREVIEW_BYTES)
        self.assertGreater(len(preview["rows"]), 0)
        self.assertLess(len(preview["rows"]), 10)
        self.assertTrue(preview["truncated"])

        for row in preview["rows"]:
            self.assertEqual(row, [value])

    def test_size_limit_accounts_for_utf8_bytes(self):
        result = QueryExecutionResult(
            columns=("description",),
            rows=(("é" * MAX_PREVIEW_BYTES,),),
        )

        self.assertIsNone(serialize_result_preview(result))

    def test_returns_none_when_first_row_is_too_large(self):
        result = QueryExecutionResult(
            columns=("description",),
            rows=(("a" * MAX_PREVIEW_BYTES,),),
        )

        self.assertIsNone(serialize_result_preview(result))

    def test_returns_none_when_columns_are_too_large(self):
        result = QueryExecutionResult(
            columns=("a" * MAX_PREVIEW_BYTES,),
            rows=(),
        )

        self.assertIsNone(serialize_result_preview(result))

    def test_preserves_empty_result(self):
        result = QueryExecutionResult(
            columns=("category",),
            rows=(),
        )

        self.assertEqual(
            serialize_result_preview(result),
            {
                "columns": ["category"],
                "rows": [],
                "row_count": 0,
                "truncated": False,
            },
        )

    def test_returns_none_for_unsupported_first_row(self):
        result = QueryExecutionResult(
            columns=("value",),
            rows=((object(),),),
        )

        self.assertIsNone(serialize_result_preview(result))

    def test_stops_at_unsupported_row(self):
        result = QueryExecutionResult(
            columns=("value",),
            rows=(
                ("valid",),
                (object(),),
                ("another valid value",),
            ),
        )

        preview = serialize_result_preview(result)

        self.assertEqual(preview["rows"], [["valid"]])
        self.assertEqual(preview["row_count"], 3)
        self.assertTrue(preview["truncated"])

    def test_rejects_non_finite_float_values(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                result = QueryExecutionResult(
                    columns=("value",),
                    rows=((value,),),
                )

                self.assertIsNone(serialize_result_preview(result))

    def test_does_not_truncate_individual_values(self):
        result = QueryExecutionResult(
            columns=("category",),
            rows=(
                ("health_beauty",),
                ("a" * MAX_PREVIEW_BYTES,),
            ),
        )

        preview = serialize_result_preview(result)

        self.assertEqual(preview["rows"], [["health_beauty"]])
        self.assertTrue(preview["truncated"])

    def test_returns_none_for_invalid_unicode_value(self):
        result = QueryExecutionResult(
            columns=("name",),
            rows=(("\ud800",),),
        )

        self.assertIsNone(
            serialize_result_preview(result),
        )

    def test_returns_none_for_invalid_unicode_column(self):
        result = QueryExecutionResult(
            columns=("\ud800",),
            rows=(("value",),),
        )

        self.assertIsNone(
            serialize_result_preview(result),
        )
