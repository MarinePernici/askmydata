from dataclasses import replace
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.catalogs.exceptions import (
    CatalogScopeNotConfiguredError,
    DataSourceNotConfiguredError,
)
from apps.catalogs.models import CatalogScope, KnowledgeCatalog, SchemaSnapshot
from apps.catalogs.readers import CatalogReader
from apps.catalogs.services import CatalogService
from apps.data_sources.exceptions import DataSourceConfigurationError
from apps.data_sources.models import DataSource
from apps.projects.models import Project
from apps.projects.tests.factories import create_test_project
from catalog.exceptions import SemanticEnrichmentError
from catalog.types import SemanticMetadata
from config.demo_datasets import DEMO_DATASETS
from connectors.types import ColumnMetadata


class FakeConnector:
    def __init__(self, config):
        self.config = config

    def discover_columns(self, schema, table):
        return [
            ColumnMetadata(
                name="id",
                data_type="bigint",
                nullable=False,
                default=None,
            )
        ]

    def discover_relationships(self, schema, table):
        return []


class FailingConnector:
    def __init__(self, config):
        self.config = config

    def discover_columns(self, schema, table):
        raise RuntimeError("Schema discovery failed")

    def discover_relationships(self, schema, table):
        return []


class CatalogStatusCheckingConnector:
    project = None

    def __init__(self, config):
        self.config = config

    def discover_columns(self, schema, table):
        catalog = KnowledgeCatalog.objects.get(
            project=self.project,
        )

        if catalog.status != KnowledgeCatalog.Status.BUILDING:
            raise AssertionError(
                f"Expected catalog to be BUILDING, got {catalog.status}"
            )

        return []

    def discover_relationships(self, schema, table):
        return []


class FakeSemanticEnricher:
    def enrich_catalog(self, catalog):
        return replace(
            catalog,
            tables=tuple(
                replace(
                    table,
                    semantic_metadata=SemanticMetadata(
                        description=f"Description for {table.name}",
                        business_synonyms=(table.name,),
                    ),
                )
                for table in catalog.tables
            ),
        )


class FailingSemanticEnricher:
    def enrich_catalog(self, catalog):
        raise SemanticEnrichmentError("Semantic enrichment failed.")


class ProjectStatusCheckingConnector:
    project = None

    def __init__(self, config):
        self.config = config

    def discover_columns(self, schema, table):
        project = Project.objects.get(
            id=self.project.id,
        )

        if project.status != Project.Status.BUILDING_CATALOG:
            raise AssertionError(
                f"Expected project to be BUILDING_CATALOG, got {project.status}"
            )

        return []

    def discover_relationships(self, schema, table):
        return []


class ProjectRegeneratingStatusCheckingConnector:
    project = None

    def __init__(self, config):
        self.config = config

    def discover_columns(self, schema, table):
        project = Project.objects.get(
            id=self.project.id,
        )

        if project.status != Project.Status.REGENERATING_CATALOG:
            raise AssertionError(
                f"Expected project to be REGENERATING_CATALOG, got {project.status}"
            )

        return []

    def discover_relationships(self, schema, table):
        return []


class CountingSemanticEnricher:
    def __init__(self):
        self.call_count = 0

    def enrich_catalog(self, catalog):
        self.call_count += 1
        return catalog


class CatalogServiceTests(TestCase):
    def test_build_for_project_uses_project_catalog_scope(self):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        service = CatalogService(
            connector_class=FakeConnector,
        )

        catalog = service.build_for_project(project)

        self.assertEqual(len(catalog.tables), 1)
        self.assertEqual(
            catalog.tables[0].schema,
            "sales",
        )
        self.assertEqual(
            catalog.tables[0].name,
            "orders",
        )

    def test_build_for_project_fails_when_data_source_is_missing(self):
        project = create_test_project(
            name="Test project",
        )

        service = CatalogService(
            connector_class=FakeConnector,
        )

        with self.assertRaises(DataSourceNotConfiguredError):
            service.build_for_project(project)

    def test_build_for_project_fails_when_catalog_scope_is_missing(self):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        service = CatalogService(
            connector_class=FakeConnector,
        )

        with self.assertRaises(CatalogScopeNotConfiguredError):
            service.build_for_project(project)

    def test_build_for_project_fails_when_data_source_is_incomplete(self):
        project = create_test_project(
            name="Test project",
        )

        DataSource.objects.create(
            project=project,
        )

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        service = CatalogService(
            connector_class=FakeConnector,
        )

        with self.assertRaises(DataSourceConfigurationError):
            service.build_for_project(project)

    @patch("apps.catalogs.services.logger")
    def test_build_for_project_persists_new_schema_snapshot(self, logger):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        knowledge_catalog = KnowledgeCatalog.objects.create(
            project=project,
        )

        service = CatalogService(
            connector_class=FakeConnector,
        )

        service.build_for_project(project)

        knowledge_catalog.refresh_from_db()

        self.assertEqual(
            knowledge_catalog.version,
            1,
        )
        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.READY,
        )

        snapshot = SchemaSnapshot.objects.get(
            catalog=knowledge_catalog,
            version=1,
        )

        self.assertEqual(
            snapshot.schema_data["tables"][0]["schema"],
            "sales",
        )
        self.assertEqual(
            snapshot.schema_data["tables"][0]["name"],
            "orders",
        )
        logger.info.assert_called_once_with(
            "Catalog built successfully.",
            extra={
                "event": "catalog.built",
                "project_id": project.id,
                "catalog_version": 1,
            },
        )

    def test_build_for_project_does_not_persist_snapshot_when_build_fails(self):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        knowledge_catalog = KnowledgeCatalog.objects.create(
            project=project,
            version=1,
            status=KnowledgeCatalog.Status.READY,
        )

        SchemaSnapshot.objects.create(
            catalog=knowledge_catalog,
            version=1,
            schema_data={"tables": []},
        )

        service = CatalogService(
            connector_class=FailingConnector,
        )

        with self.assertRaises(RuntimeError):
            service.build_for_project(project)

        knowledge_catalog.refresh_from_db()

        self.assertEqual(
            knowledge_catalog.version,
            1,
        )
        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.READY,
        )
        self.assertEqual(
            knowledge_catalog.snapshots.count(),
            1,
        )

    def test_first_build_failure_marks_catalog_as_failed(self):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        service = CatalogService(
            connector_class=FailingConnector,
        )

        with self.assertRaises(RuntimeError):
            service.build_for_project(project)

        knowledge_catalog = KnowledgeCatalog.objects.get(
            project=project,
        )

        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.FAILED,
        )
        self.assertEqual(
            knowledge_catalog.version,
            0,
        )
        self.assertEqual(
            knowledge_catalog.snapshots.count(),
            0,
        )

    def test_catalog_is_building_while_catalog_is_generated(self):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        CatalogStatusCheckingConnector.project = project

        service = CatalogService(
            connector_class=CatalogStatusCheckingConnector,
        )

        service.build_for_project(project)

        knowledge_catalog = KnowledgeCatalog.objects.get(
            project=project,
        )

        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.READY,
        )
        self.assertEqual(
            knowledge_catalog.version,
            1,
        )

    @patch("apps.catalogs.services.logger")
    def test_successful_regeneration_creates_new_snapshot_version(self, logger):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        knowledge_catalog = KnowledgeCatalog.objects.create(
            project=project,
            version=1,
            status=KnowledgeCatalog.Status.READY,
        )

        SchemaSnapshot.objects.create(
            catalog=knowledge_catalog,
            version=1,
            schema_data={
                "tables": [],
            },
        )

        service = CatalogService(
            connector_class=FakeConnector,
        )

        service.build_for_project(project)

        knowledge_catalog.refresh_from_db()

        self.assertEqual(
            knowledge_catalog.version,
            2,
        )
        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.READY,
        )

        self.assertEqual(
            list(
                knowledge_catalog.snapshots.order_by("version").values_list(
                    "version", flat=True
                )
            ),
            [1, 2],
        )
        logger.info.assert_called_once_with(
            "Catalog built successfully.",
            extra={
                "event": "catalog.built",
                "project_id": project.id,
                "catalog_version": 2,
            },
        )

    def test_build_for_project_persists_semantically_enriched_catalog(self):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        service = CatalogService(
            connector_class=FakeConnector,
            semantic_enricher=FakeSemanticEnricher(),
        )

        service.build_for_project(project)

        knowledge_catalog = KnowledgeCatalog.objects.get(
            project=project,
        )

        snapshot = knowledge_catalog.snapshots.get(
            version=1,
        )

        table_data = snapshot.schema_data["tables"][0]

        self.assertEqual(
            table_data["semantic_metadata"]["description"],
            "Description for orders",
        )

    def test_build_for_project_marks_catalog_failed_when_semantic_enrichment_fails(
        self,
    ):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        service = CatalogService(
            connector_class=FakeConnector,
            semantic_enricher=FailingSemanticEnricher(),
        )

        with self.assertRaises(SemanticEnrichmentError):
            service.build_for_project(project)

        knowledge_catalog = KnowledgeCatalog.objects.get(
            project=project,
        )

        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.FAILED,
        )
        self.assertEqual(
            knowledge_catalog.version,
            0,
        )
        self.assertEqual(
            knowledge_catalog.snapshots.count(),
            0,
        )

    def test_regeneration_preserves_previous_catalog_when_semantic_enrichment_fails(
        self,
    ):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        successful_service = CatalogService(
            connector_class=FakeConnector,
            semantic_enricher=FakeSemanticEnricher(),
        )

        successful_service.build_for_project(project)

        failing_service = CatalogService(
            connector_class=FakeConnector,
            semantic_enricher=FailingSemanticEnricher(),
        )

        with self.assertRaises(SemanticEnrichmentError):
            failing_service.build_for_project(project)

        knowledge_catalog = KnowledgeCatalog.objects.get(
            project=project,
        )

        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.READY,
        )
        self.assertEqual(
            knowledge_catalog.version,
            1,
        )
        self.assertEqual(
            knowledge_catalog.snapshots.count(),
            1,
        )
        self.assertTrue(
            knowledge_catalog.snapshots.filter(
                version=1,
            ).exists()
        )
        self.assertFalse(
            knowledge_catalog.snapshots.filter(
                version=2,
            ).exists()
        )

    def test_first_build_marks_project_as_building_catalog(self):
        project = create_test_project(
            name="Test project",
            status=Project.Status.CONFIGURING,
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        ProjectStatusCheckingConnector.project = project

        service = CatalogService(
            connector_class=ProjectStatusCheckingConnector,
        )

        service.build_for_project(project)

    def test_regeneration_marks_project_as_regenerating_catalog(self):
        project = create_test_project(
            name="Test project",
            status=Project.Status.READY,
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        knowledge_catalog = KnowledgeCatalog.objects.create(
            project=project,
            version=1,
            status=KnowledgeCatalog.Status.READY,
        )

        SchemaSnapshot.objects.create(
            catalog=knowledge_catalog,
            version=1,
            schema_data={
                "tables": [],
            },
        )

        ProjectRegeneratingStatusCheckingConnector.project = project

        service = CatalogService(
            connector_class=ProjectRegeneratingStatusCheckingConnector,
        )

        service.build_for_project(project)

    def test_successful_first_build_marks_project_as_ready(self):
        project = create_test_project(
            name="Test project",
            status=Project.Status.CONFIGURING,
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        service = CatalogService(
            connector_class=FakeConnector,
        )

        service.build_for_project(project)

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.READY,
        )

    def test_successful_regeneration_marks_project_as_ready(self):
        project = create_test_project(
            name="Test project",
            status=Project.Status.READY,
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        knowledge_catalog = KnowledgeCatalog.objects.create(
            project=project,
            version=1,
            status=KnowledgeCatalog.Status.READY,
        )

        SchemaSnapshot.objects.create(
            catalog=knowledge_catalog,
            version=1,
            schema_data={"tables": []},
        )

        service = CatalogService(
            connector_class=FakeConnector,
        )

        service.build_for_project(project)

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.READY,
        )

    def test_first_build_failure_returns_project_to_configuring(self):
        project = create_test_project(
            name="Test project",
            status=Project.Status.CONFIGURING,
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        service = CatalogService(
            connector_class=FailingConnector,
        )

        with self.assertRaises(RuntimeError):
            service.build_for_project(project)

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.CONFIGURING,
        )

    def test_regeneration_failure_returns_project_to_ready(self):
        project = create_test_project(
            name="Test project",
            status=Project.Status.READY,
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        knowledge_catalog = KnowledgeCatalog.objects.create(
            project=project,
            version=1,
            status=KnowledgeCatalog.Status.READY,
        )

        SchemaSnapshot.objects.create(
            catalog=knowledge_catalog,
            version=1,
            schema_data={"tables": []},
        )

        service = CatalogService(
            connector_class=FailingConnector,
        )

        with self.assertRaises(RuntimeError):
            service.build_for_project(project)

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.READY,
        )

    def test_semantic_enrichment_is_called_once_per_build(self):
        project = create_test_project(
            name="Test project",
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        semantic_enricher = CountingSemanticEnricher()

        service = CatalogService(
            connector_class=FakeConnector,
            semantic_enricher=semantic_enricher,
        )

        service.build_for_project(project)

        self.assertEqual(
            semantic_enricher.call_count,
            1,
        )

    def test_stale_catalog_build_failure_keeps_project_configuring(self):
        project = create_test_project(
            name="Test project",
            status=Project.Status.CONFIGURING,
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="new_database",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        knowledge_catalog = KnowledgeCatalog.objects.create(
            project=project,
            version=1,
            status=KnowledgeCatalog.Status.STALE,
        )

        SchemaSnapshot.objects.create(
            catalog=knowledge_catalog,
            version=1,
            schema_data={"tables": []},
        )

        service = CatalogService(
            connector_class=FailingConnector,
        )

        with self.assertRaises(RuntimeError):
            service.build_for_project(project)

        project.refresh_from_db()
        knowledge_catalog.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.CONFIGURING,
        )
        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.STALE,
        )
        self.assertEqual(
            knowledge_catalog.version,
            1,
        )
        self.assertEqual(
            knowledge_catalog.snapshots.count(),
            1,
        )

    def test_stale_catalog_successful_build_creates_new_version_and_marks_ready(self):
        project = create_test_project(
            name="Test project",
            status=Project.Status.CONFIGURING,
        )

        data_source = DataSource(
            project=project,
            host="localhost",
            port=5432,
            database="new_database",
            username="readonly",
        )
        data_source.set_password("secret-password")
        data_source.save()

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        knowledge_catalog = KnowledgeCatalog.objects.create(
            project=project,
            version=1,
            status=KnowledgeCatalog.Status.STALE,
        )

        SchemaSnapshot.objects.create(
            catalog=knowledge_catalog,
            version=1,
            schema_data={"tables": []},
        )

        service = CatalogService(
            connector_class=FakeConnector,
        )

        service.build_for_project(project)

        project.refresh_from_db()
        knowledge_catalog.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.READY,
        )
        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.READY,
        )
        self.assertEqual(
            knowledge_catalog.version,
            2,
        )
        self.assertEqual(
            list(
                knowledge_catalog.snapshots.order_by("version").values_list(
                    "version", flat=True
                )
            ),
            [1, 2],
        )


@override_settings(PUBLIC_DEMO_MODE=False)
class CatalogBusinessContextTests(TestCase):
    def setUp(self):
        self.project = create_test_project(
            name="Business context project",
            status=Project.Status.CONFIGURING,
        )

        self.project.business_context = "Original business context."
        self.project.save(update_fields=["business_context"])

        self.data_source = DataSource(
            project=self.project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        self.data_source.set_password("secret-password")
        self.data_source.save()

        CatalogScope.objects.create(
            project=self.project,
            selected_tables=[
                {
                    "schema": "sales",
                    "table": "orders",
                }
            ],
        )

        self.service = CatalogService(
            connector_class=FakeConnector,
        )

    def test_standard_build_uses_project_business_context(self):
        catalog = self.service.build_for_project(self.project)

        self.assertEqual(
            catalog.business_context,
            "Original business context.",
        )

        snapshot = SchemaSnapshot.objects.get(
            catalog__project=self.project,
            version=1,
        )

        self.assertEqual(
            snapshot.schema_data["business_context"],
            "Original business context.",
        )

    def test_standard_build_supports_empty_business_context(self):
        self.project.business_context = ""
        self.project.save(update_fields=["business_context"])

        catalog = self.service.build_for_project(self.project)

        self.assertEqual(catalog.business_context, "")

        snapshot = SchemaSnapshot.objects.get(
            catalog__project=self.project,
            version=1,
        )

        self.assertEqual(
            snapshot.schema_data["business_context"],
            "",
        )

    def test_business_context_is_available_during_semantic_enrichment(self):
        semantic_enricher = FakeSemanticEnricher()

        service = CatalogService(
            connector_class=FakeConnector,
            semantic_enricher=semantic_enricher,
        )

        with patch.object(
            semantic_enricher,
            "enrich_catalog",
            wraps=semantic_enricher.enrich_catalog,
        ) as enrich_mock:
            catalog = service.build_for_project(self.project)

        enrich_mock.assert_called_once()

        received_catalog = enrich_mock.call_args.args[0]

        self.assertEqual(
            received_catalog.business_context,
            "Original business context.",
        )
        self.assertEqual(
            catalog.business_context,
            "Original business context.",
        )

        snapshot = SchemaSnapshot.objects.get(
            catalog__project=self.project,
            version=1,
        )

        self.assertEqual(
            snapshot.schema_data["business_context"],
            "Original business context.",
        )
        self.assertEqual(
            snapshot.schema_data["tables"][0]["semantic_metadata"]["description"],
            "Description for orders",
        )

    @override_settings(
        PUBLIC_DEMO_MODE=True,
        DEMO_DB_HOST="demo-db",
        DEMO_DB_PORT=5432,
    )
    @patch.dict(
        "os.environ",
        {
            "DEMO_EEG_PASSWORD": "test-secret",
            "DEMO_PAGILA_PASSWORD": "test-secret",
            "DEMO_OLIST_PASSWORD": "test-secret",
            "DEMO_BADMINTON_PASSWORD": "test-secret",
        },
    )
    def test_public_demo_uses_server_defined_business_context(self):
        for version, (dataset_key, dataset) in enumerate(
            DEMO_DATASETS.items(),
            start=1,
        ):
            with self.subTest(dataset_key=dataset_key):
                self.data_source.demo_dataset_key = dataset_key
                self.data_source.save(
                    update_fields=["demo_dataset_key"],
                )

                catalog = self.service.build_for_project(self.project)

                self.assertEqual(
                    catalog.business_context,
                    dataset.business_context,
                )

                snapshot = SchemaSnapshot.objects.get(
                    catalog__project=self.project,
                    version=version,
                )

                self.assertEqual(
                    snapshot.schema_data["business_context"],
                    dataset.business_context,
                )

                self.project.refresh_from_db()

                self.assertEqual(
                    self.project.business_context,
                    "Original business context.",
                )

    def test_regeneration_persists_updated_business_context(self):
        self.service.build_for_project(self.project)

        self.project.business_context = "Updated business context."
        self.project.save(update_fields=["business_context"])

        catalog = self.service.build_for_project(self.project)

        self.assertEqual(
            catalog.business_context,
            "Updated business context.",
        )

        knowledge_catalog = KnowledgeCatalog.objects.get(
            project=self.project,
        )

        self.assertEqual(knowledge_catalog.version, 2)
        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.READY,
        )

        first_snapshot = knowledge_catalog.snapshots.get(version=1)
        second_snapshot = knowledge_catalog.snapshots.get(version=2)

        self.assertEqual(
            first_snapshot.schema_data["business_context"],
            "Original business context.",
        )
        self.assertEqual(
            second_snapshot.schema_data["business_context"],
            "Updated business context.",
        )

    def test_failed_regeneration_preserves_previous_business_context(self):
        self.service.build_for_project(self.project)

        self.project.business_context = "Updated business context."
        self.project.save(update_fields=["business_context"])

        failing_service = CatalogService(
            connector_class=FakeConnector,
            semantic_enricher=FailingSemanticEnricher(),
        )

        with self.assertRaises(SemanticEnrichmentError):
            failing_service.build_for_project(self.project)

        self.project.refresh_from_db()

        knowledge_catalog = KnowledgeCatalog.objects.get(
            project=self.project,
        )

        self.assertEqual(knowledge_catalog.version, 1)
        self.assertEqual(
            knowledge_catalog.status,
            KnowledgeCatalog.Status.READY,
        )
        self.assertEqual(
            self.project.status,
            Project.Status.READY,
        )
        self.assertEqual(
            self.project.business_context,
            "Updated business context.",
        )
        self.assertEqual(
            knowledge_catalog.snapshots.count(),
            1,
        )

        snapshot = knowledge_catalog.snapshots.get(version=1)

        self.assertEqual(
            snapshot.schema_data["business_context"],
            "Original business context.",
        )

    def test_active_business_context_changes_only_after_successful_regeneration(
        self,
    ):
        reader = CatalogReader()

        self.service.build_for_project(self.project)
        self.project.refresh_from_db()

        self.assertEqual(
            reader.get_current(self.project).business_context,
            "Original business context.",
        )

        self.project.business_context = "Second business context."
        self.project.save(update_fields=["business_context"])

        self.assertEqual(
            reader.get_current(self.project).business_context,
            "Original business context.",
        )

        self.service.build_for_project(self.project)
        self.project.refresh_from_db()

        self.assertEqual(
            reader.get_current(self.project).business_context,
            "Second business context.",
        )

        self.project.business_context = "Third business context."
        self.project.save(update_fields=["business_context"])

        failing_service = CatalogService(
            connector_class=FakeConnector,
            semantic_enricher=FailingSemanticEnricher(),
        )

        with self.assertRaises(SemanticEnrichmentError):
            failing_service.build_for_project(self.project)

        self.project.refresh_from_db()

        self.assertEqual(
            self.project.business_context,
            "Third business context.",
        )
        self.assertEqual(
            reader.get_current(self.project).business_context,
            "Second business context.",
        )
