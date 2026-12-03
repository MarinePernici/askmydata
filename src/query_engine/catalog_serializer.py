import json

from catalog.types import KnowledgeCatalog


class CatalogSerializer:
    """Serialize a Knowledge Catalog for use as LLM context."""

    def serialize(self, catalog: KnowledgeCatalog) -> str:
        lines: list[str] = []

        if catalog.business_context:
            lines.extend(
                [
                    "BUSINESS CONTEXT",
                    json.dumps(
                        catalog.business_context,
                        ensure_ascii=False,
                    ),
                    "",
                ]
            )

        for table in catalog.tables:
            lines.append(f"TABLE {table.schema}.{table.name}")

            if table.semantic_metadata is not None:
                lines.append(f"  DESCRIPTION {table.semantic_metadata.description}")

                if table.semantic_metadata.business_synonyms:
                    lines.append(
                        "  SYNONYMS "
                        + ", ".join(table.semantic_metadata.business_synonyms)
                    )

            for column in table.columns:
                nullable = "NULL" if column.nullable else "NOT NULL"
                lines.append(f"  COLUMN {column.name} {column.data_type} {nullable}")

            for relationship in table.relationships:
                lines.append(
                    "  FOREIGN KEY "
                    f"{relationship.source_schema}."
                    f"{relationship.source_table}."
                    f"{relationship.source_column} -> "
                    f"{relationship.target_schema}."
                    f"{relationship.target_table}."
                    f"{relationship.target_column}"
                )

        return "\n".join(lines)
