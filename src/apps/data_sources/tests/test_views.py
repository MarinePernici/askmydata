from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.catalogs.exceptions import CatalogNotReadyError
from apps.catalogs.models import CatalogScope
from apps.data_sources.exceptions import DataSourceConnectionError
from apps.data_sources.models import DataSource
from apps.data_sources.services import DataSourceService
from apps.projects.models import Project
from catalog.types import KnowledgeCatalog, RelationshipMetadata, TableMetadata
from connectors.postgresql import PostgreSQLConnector
from connectors.types import ColumnMetadata


@override_settings(PUBLIC_DEMO_MODE=False)
class DataSourceConfigurationViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="source-configuration-user",
            password="test-password",
        )
        self.client.force_login(self.user)

        self.project = Project.objects.create(
            owner=self.user,
            name="My project",
            description="Original description.",
            business_context="Original business context.",
            status=Project.Status.CONFIGURING,
        )

        self.url = reverse(
            "data-source-configure",
            kwargs={"project_id": self.project.id},
        )

        self.payload = {
            "name": "Updated project",
            "description": "Updated description.",
            "host": "db.example.com",
            "port": 5432,
            "database": "analytics",
            "username": "readonly",
            "password": "new-secret",
        }

    def _create_existing_source(self):
        data_source = DataSource.objects.create(
            project=self.project,
            host="db.example.com",
            port=5432,
            database="analytics",
            username="readonly",
            connection_status=DataSource.ConnectionStatus.CONNECTED,
        )
        data_source.set_password("old-secret")
        data_source.save()

        return data_source

    def _create_existing_scope(self):
        return CatalogScope.objects.create(
            project=self.project,
            selected_tables=[
                {
                    "schema": "public",
                    "table": "customers",
                },
            ],
        )

    def _assert_project_unchanged(self):
        self.project.refresh_from_db()

        self.assertEqual(self.project.name, "My project")
        self.assertEqual(
            self.project.description,
            "Original description.",
        )
        self.assertEqual(
            self.project.business_context,
            "Original business context.",
        )

    def _assert_source_unchanged(self, data_source):
        data_source.refresh_from_db()

        self.assertEqual(data_source.host, "db.example.com")
        self.assertEqual(data_source.port, 5432)
        self.assertEqual(data_source.database, "analytics")
        self.assertEqual(data_source.username, "readonly")
        self.assertEqual(data_source.get_password(), "old-secret")
        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )

    def _assert_redirect_to_catalog_scope(self, response):
        self.assertRedirects(
            response,
            reverse(
                "catalog-scope",
                kwargs={"project_id": self.project.id},
            ),
            fetch_redirect_response=False,
        )

    @patch.object(PostgreSQLConnector, "test_connection")
    def test_user_cannot_configure_another_users_project(
        self,
        mock_connection,
    ):
        other_user = get_user_model().objects.create_user(
            username="other-user",
            password="test-password",
        )
        self.client.force_login(other_user)

        for method in ("get", "post"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(
                    self.url,
                    self.payload,
                )

                self.assertEqual(response.status_code, 404)

        self._assert_project_unchanged()
        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )
        mock_connection.assert_not_called()

    def test_user_can_access_combined_configuration_form(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "projects/project_setup.html",
        )
        self.assertContains(response, "Create project")
        self.assertContains(response, "Data source")

        project_form = response.context["project_form"]
        data_source_form = response.context["data_source_form"]

        self.assertEqual(
            project_form["name"].value(),
            "My project",
        )
        self.assertEqual(
            project_form["description"].value(),
            "Original description.",
        )
        self.assertIn("host", data_source_form.fields)
        self.assertNotContains(
            response,
            'name="business_context"',
        )

    @patch.object(PostgreSQLConnector, "test_connection")
    def test_archived_project_cannot_access_configuration(
        self,
        mock_connection,
    ):
        data_source = self._create_existing_source()

        self.project.status = Project.Status.ARCHIVED
        self.project.save(update_fields=["status"])

        for method in ("get", "post"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(
                    self.url,
                    self.payload,
                )

                self.assertRedirects(
                    response,
                    reverse(
                        "project-detail",
                        kwargs={"project_id": self.project.id},
                    ),
                    fetch_redirect_response=False,
                )

        self._assert_project_unchanged()
        self._assert_source_unchanged(data_source)
        mock_connection.assert_not_called()

    @patch.object(PostgreSQLConnector, "test_connection")
    def test_ready_project_cannot_access_configuration(
        self,
        mock_connection,
    ):
        data_source = self._create_existing_source()

        self.project.status = Project.Status.READY
        self.project.save(update_fields=["status"])

        for method in ("get", "post"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(
                    self.url,
                    self.payload,
                )

                self.assertRedirects(
                    response,
                    reverse(
                        "project-detail",
                        kwargs={"project_id": self.project.id},
                    ),
                    fetch_redirect_response=False,
                )

        self._assert_project_unchanged()
        self._assert_source_unchanged(data_source)
        mock_connection.assert_not_called()

    @patch.object(PostgreSQLConnector, "test_connection")
    def test_invalid_data_source_form_is_not_persisted(
        self,
        mock_connection,
    ):
        response = self.client.post(
            self.url,
            {
                **self.payload,
                "host": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "host",
            response.context["data_source_form"].errors,
        )
        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )

        self._assert_project_unchanged()
        mock_connection.assert_not_called()

    @patch.object(PostgreSQLConnector, "test_connection")
    def test_invalid_project_form_preserves_configuration(
        self,
        mock_connection,
    ):
        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "name": "",
                "host": "new-db.example.com",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "name",
            response.context["project_form"].errors,
        )

        self._assert_project_unchanged()
        self._assert_source_unchanged(data_source)
        self.assertTrue(CatalogScope.objects.filter(pk=scope.pk).exists())

        mock_connection.assert_not_called()

    @patch.object(
        PostgreSQLConnector,
        "has_read_only_permissions",
        return_value=True,
    )
    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=True,
    )
    def test_valid_configuration_updates_project_and_source(
        self,
        mock_connection,
        mock_permissions,
    ):
        response = self.client.post(
            self.url,
            self.payload,
        )

        self._assert_redirect_to_catalog_scope(response)

        self.project.refresh_from_db()

        data_source = DataSource.objects.get(
            project=self.project,
        )

        self.assertEqual(self.project.name, "Updated project")
        self.assertEqual(
            self.project.description,
            "Updated description.",
        )
        self.assertEqual(
            self.project.business_context,
            "Original business context.",
        )
        self.assertEqual(
            self.project.status,
            Project.Status.CONFIGURING,
        )

        self.assertEqual(data_source.host, self.payload["host"])
        self.assertEqual(data_source.port, self.payload["port"])
        self.assertEqual(
            data_source.database,
            self.payload["database"],
        )
        self.assertEqual(
            data_source.username,
            self.payload["username"],
        )
        self.assertEqual(
            data_source.get_password(),
            self.payload["password"],
        )
        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )
        self.assertEqual(
            Project.objects.filter(owner=self.user).count(),
            1,
        )

        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=False,
    )
    def test_connection_failure_displays_form_error(
        self,
        mock_connection,
    ):
        response = self.client.post(
            self.url,
            self.payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Unable to connect to the data source.",
        )
        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )

        self._assert_project_unchanged()
        mock_connection.assert_called_once()

    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=False,
    )
    def test_connection_failure_displays_french_form_error(
        self,
        mock_connection,
    ):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "fr"

        response = self.client.post(
            self.url,
            self.payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Impossible de se connecter à la source de données.",
        )
        self.assertNotContains(
            response,
            "Unable to connect to the data source.",
        )
        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )

        self._assert_project_unchanged()
        mock_connection.assert_called_once()

    @patch.object(
        DataSourceService,
        "validate_connection",
        side_effect=DataSourceConnectionError(
            "Connection failed: host=internal-db password=test-secret"
        ),
    )
    def test_unknown_connection_error_displays_safe_form_error(
        self,
        mock_validation,
    ):
        response = self.client.post(
            self.url,
            self.payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Unable to configure the data source. Please try again.",
        )
        self.assertNotContains(response, "internal-db")
        self.assertNotContains(response, "test-secret")
        self.assertNotContains(response, "Connection failed:")
        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )

        self._assert_project_unchanged()
        mock_validation.assert_called_once()

    def test_existing_data_source_prefills_form_without_password(self):
        data_source = self._create_existing_source()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        form = response.context["data_source_form"]

        self.assertEqual(form["host"].value(), data_source.host)
        self.assertEqual(form["port"].value(), data_source.port)
        self.assertEqual(
            form["database"].value(),
            data_source.database,
        )
        self.assertEqual(
            form["username"].value(),
            data_source.username,
        )
        self.assertFalse(form["password"].value())

        self.assertNotContains(response, "old-secret")
        self.assertNotContains(
            response,
            data_source.encrypted_password,
        )

    @patch.object(PostgreSQLConnector, "test_connection")
    def test_existing_data_source_requires_password(
        self,
        mock_connection,
    ):
        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "host": "new-db.example.com",
                "password": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "password",
            response.context["data_source_form"].errors,
        )
        self.assertContains(response, "This field is required.")

        self._assert_project_unchanged()
        self._assert_source_unchanged(data_source)
        self.assertTrue(CatalogScope.objects.filter(pk=scope.pk).exists())

        mock_connection.assert_not_called()

    @patch.object(
        PostgreSQLConnector,
        "has_read_only_permissions",
        return_value=True,
    )
    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=True,
    )
    def test_unchanged_source_preserves_catalog_scope(
        self,
        mock_connection,
        mock_permissions,
    ):
        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        original_selection = scope.selected_tables

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "password": "old-secret",
            },
        )

        self._assert_redirect_to_catalog_scope(response)

        scope.refresh_from_db()
        self.assertEqual(
            scope.selected_tables,
            original_selection,
        )

        self._assert_source_unchanged(data_source)

        self.project.refresh_from_db()
        self.assertEqual(self.project.name, "Updated project")
        self.assertEqual(
            self.project.business_context,
            "Original business context.",
        )

        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch.object(
        PostgreSQLConnector,
        "has_read_only_permissions",
        return_value=True,
    )
    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=True,
    )
    def test_password_change_preserves_catalog_scope(
        self,
        mock_connection,
        mock_permissions,
    ):
        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        original_selection = scope.selected_tables

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "name": self.project.name,
                "description": self.project.description,
            },
        )

        self._assert_redirect_to_catalog_scope(response)

        data_source.refresh_from_db()
        scope.refresh_from_db()

        self.assertEqual(
            data_source.get_password(),
            "new-secret",
        )
        self.assertEqual(
            scope.selected_tables,
            original_selection,
        )

        self._assert_project_unchanged()

        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch.object(
        PostgreSQLConnector,
        "has_read_only_permissions",
        return_value=True,
    )
    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=True,
    )
    def test_changed_source_resets_catalog_scope(
        self,
        mock_connection,
        mock_permissions,
    ):
        data_source = self._create_existing_source()
        self._create_existing_scope()

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "host": "new-db.example.com",
                "port": 5433,
                "database": "new_analytics",
                "username": "new_readonly",
            },
        )

        self._assert_redirect_to_catalog_scope(response)

        data_source.refresh_from_db()
        self.project.refresh_from_db()

        self.assertEqual(
            data_source.host,
            "new-db.example.com",
        )
        self.assertEqual(data_source.port, 5433)
        self.assertEqual(data_source.database, "new_analytics")
        self.assertEqual(data_source.username, "new_readonly")
        self.assertEqual(
            data_source.get_password(),
            "new-secret",
        )
        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )
        self.assertFalse(
            CatalogScope.objects.filter(
                project=self.project,
            ).exists()
        )
        self.assertEqual(
            DataSource.objects.filter(
                project=self.project,
            ).count(),
            1,
        )
        self.assertEqual(self.project.name, "Updated project")
        self.assertEqual(
            self.project.business_context,
            "Original business context.",
        )

        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=False,
    )
    def test_failed_reconfiguration_preserves_existing_configuration(
        self,
        mock_connection,
    ):
        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        original_selection = scope.selected_tables

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "host": "new-db.example.com",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Unable to connect to the data source.",
        )

        self._assert_project_unchanged()
        self._assert_source_unchanged(data_source)

        scope.refresh_from_db()
        self.assertEqual(
            scope.selected_tables,
            original_selection,
        )

        mock_connection.assert_called_once()

    @patch.object(
        PostgreSQLConnector,
        "has_read_only_permissions",
        return_value=False,
    )
    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=True,
    )
    def test_non_read_only_source_preserves_existing_configuration(
        self,
        mock_connection,
        mock_permissions,
    ):
        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "host": "new-db.example.com",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["data_source_form"].non_field_errors())

        self._assert_project_unchanged()
        self._assert_source_unchanged(data_source)
        self.assertTrue(CatalogScope.objects.filter(pk=scope.pk).exists())

        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch.object(
        PostgreSQLConnector,
        "has_read_only_permissions",
        return_value=True,
    )
    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=True,
    )
    def test_reconfiguration_rolls_back_if_persistence_fails(
        self,
        mock_connection,
        mock_permissions,
    ):
        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        original_persist = DataSourceService.persist_validated_connection

        def persist_then_fail(service, *args, **kwargs):
            original_persist(service, *args, **kwargs)
            raise RuntimeError("Simulated persistence failure.")

        with (
            patch.object(
                DataSourceService,
                "persist_validated_connection",
                autospec=True,
                side_effect=persist_then_fail,
            ),
            self.assertRaises(RuntimeError),
        ):
            self.client.post(
                self.url,
                {
                    **self.payload,
                    "host": "new-db.example.com",
                },
            )

        self._assert_project_unchanged()
        self._assert_source_unchanged(data_source)
        self.assertTrue(CatalogScope.objects.filter(pk=scope.pk).exists())

        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()


class DataOverviewViewTests(TestCase):
    def test_user_can_access_data_overview_for_own_project(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        data_source = DataSource.objects.create(
            project=project,
            host="db.example.com",
            port=5432,
            database="analytics",
            username="readonly",
            connection_status=DataSource.ConnectionStatus.CONNECTED,
        )
        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {"schema": "sales", "table": "customers"},
                {"schema": "sales", "table": "orders"},
            ],
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-overview",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["project"], project)
        self.assertEqual(response.context["data_source"], data_source)
        self.assertEqual(
            response.context["selected_tables_count"],
            2,
        )

    def test_user_cannot_access_data_overview_for_another_users_project(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        other_user = get_user_model().objects.create_user(
            username="other-user",
            password="test-password",
        )
        project = Project.objects.create(
            owner=other_user,
            name="Other project",
        )
        DataSource.objects.create(
            project=project,
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-overview",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

    def test_data_overview_returns_404_when_data_source_is_missing(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-overview",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

    def test_data_overview_has_zero_selected_tables_when_scope_is_missing(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        DataSource.objects.create(
            project=project,
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-overview",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["selected_tables_count"],
            0,
        )

    def test_data_overview_displays_test_connection_action(self):
        user = get_user_model().objects.create_user(
            username="marine-test-action",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        DataSource.objects.create(
            project=project,
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-overview",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse(
                "data-test-connection",
                kwargs={"project_id": project.id},
            ),
        )
        self.assertContains(response, "Test connection")

    def test_data_overview_disables_test_connection_for_archived_project(self):
        user = get_user_model().objects.create_user(
            username="marine-archived-overview",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Archived project",
            status=Project.Status.ARCHIVED,
        )
        DataSource.objects.create(
            project=project,
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-overview",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test connection")
        self.assertContains(response, "disabled")


class DataSchemaViewTests(TestCase):
    @patch("apps.data_sources.views.CatalogReader")
    def test_user_can_access_schema_for_own_project(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        table = TableMetadata(
            schema="sales",
            name="customers",
            columns=(),
            relationships=(),
        )
        catalog = KnowledgeCatalog(
            tables=(table,),
        )

        catalog_reader_class.return_value.get_current.return_value = catalog

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-schema",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["project"], project)
        self.assertEqual(response.context["catalog"], catalog)
        self.assertEqual(response.context["selected_table"], table)

        catalog_reader_class.return_value.get_current.assert_called_once_with(project)

    @patch("apps.data_sources.views.CatalogReader")
    def test_user_cannot_access_schema_for_another_users_project(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        other_user = get_user_model().objects.create_user(
            username="other-user",
            password="test-password",
        )
        project = Project.objects.create(
            owner=other_user,
            name="Other project",
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-schema",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)
        catalog_reader_class.return_value.get_current.assert_not_called()

    @patch("apps.data_sources.views.CatalogReader")
    def test_schema_is_available_when_catalog_is_not_ready(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        catalog_reader_class.return_value.get_current.side_effect = (
            CatalogNotReadyError("Project knowledge catalog is not ready.")
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-schema",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["catalog"])

    @patch("apps.data_sources.views.CatalogReader")
    def test_schema_selects_first_table_by_default(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-default",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        customers = TableMetadata(
            schema="sales",
            name="customers",
            columns=(),
            relationships=(),
        )
        orders = TableMetadata(
            schema="sales",
            name="orders",
            columns=(),
            relationships=(),
        )
        catalog = KnowledgeCatalog(
            tables=(customers, orders),
        )

        catalog_reader_class.return_value.get_current.return_value = catalog

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-schema",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_table"], customers)

    @patch("apps.data_sources.views.CatalogReader")
    def test_schema_selects_requested_table(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-selected",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        customers = TableMetadata(
            schema="sales",
            name="customers",
            columns=(),
            relationships=(),
        )
        orders = TableMetadata(
            schema="sales",
            name="orders",
            columns=(),
            relationships=(),
        )
        catalog = KnowledgeCatalog(
            tables=(customers, orders),
        )

        catalog_reader_class.return_value.get_current.return_value = catalog

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-schema",
                kwargs={"project_id": project.id},
            ),
            {
                "table": "sales.orders",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_table"], orders)

    @patch("apps.data_sources.views.CatalogReader")
    def test_schema_separates_references_and_referenced_by(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-relationships",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        relationship = RelationshipMetadata(
            source_schema="sales",
            source_table="orders",
            source_column="customer_id",
            target_schema="sales",
            target_table="customers",
            target_column="id",
        )

        customers = TableMetadata(
            schema="sales",
            name="customers",
            columns=(),
            relationships=(relationship,),
        )
        orders = TableMetadata(
            schema="sales",
            name="orders",
            columns=(
                ColumnMetadata(
                    name="id",
                    data_type="bigint",
                    nullable=False,
                    default=None,
                    is_primary_key=True,
                ),
                ColumnMetadata(
                    name="customer_id",
                    data_type="bigint",
                    nullable=False,
                    default=None,
                ),
            ),
            relationships=(relationship,),
        )

        catalog = KnowledgeCatalog(
            tables=(customers, orders),
        )

        catalog_reader_class.return_value.get_current.return_value = catalog
        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-schema",
                kwargs={"project_id": project.id},
            ),
            {"table": "sales.customers"},
        )

        self.assertEqual(response.context["references"], ())
        self.assertEqual(
            response.context["referenced_by"],
            (relationship,),
        )

        response = self.client.get(
            reverse(
                "data-schema",
                kwargs={"project_id": project.id},
            ),
            {"table": "sales.orders"},
        )

        self.assertEqual(
            response.context["references"],
            (relationship,),
        )
        self.assertEqual(response.context["referenced_by"], ())
        self.assertEqual(
            response.context["foreign_key_columns"],
            frozenset({"customer_id"}),
        )
        self.assertContains(
            response,
            (
                '<span class="schema-column-key-badge '
                'schema-column-key-badge-foreign">FK</span>'
            ),
            html=True,
        )
        self.assertEqual(
            response.content.decode().count('class="schema-column-key-badge '),
            2,
        )

    @patch("apps.data_sources.views.CatalogReader")
    def test_schema_displays_primary_key_metadata(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-primary-key",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        table = TableMetadata(
            schema="sales",
            name="customers",
            columns=(
                ColumnMetadata(
                    name="id",
                    data_type="bigint",
                    nullable=False,
                    default=None,
                    is_primary_key=True,
                ),
                ColumnMetadata(
                    name="name",
                    data_type="character varying",
                    nullable=False,
                    default=None,
                ),
            ),
            relationships=(),
        )
        catalog = KnowledgeCatalog(
            tables=(table,),
        )

        catalog_reader_class.return_value.get_current.return_value = catalog

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-schema",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertContains(response, "id")
        self.assertContains(
            response,
            (
                '<span class="schema-column-key-badge '
                'schema-column-key-badge-primary">PK</span>'
            ),
            html=True,
        )
        self.assertEqual(
            response.content.decode().count('class="schema-column-key-badge '),
            1,
        )


class DataTestConnectionViewTests(TestCase):
    @patch("apps.data_sources.views.DataSourceService")
    def test_owner_can_test_data_source_connection(
        self,
        data_source_service_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-test-connection",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        data_source = DataSource.objects.create(
            project=project,
        )

        data_source_service_class.return_value.test_connection.return_value = True

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "data-test-connection",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse(
                "data-overview",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )
        data_source_service_class.return_value.test_connection.assert_called_once_with(
            data_source
        )

    @override_settings(PUBLIC_DEMO_MODE=False)
    def test_invalid_credentials_do_not_cause_server_error(self):
        user = get_user_model().objects.create_user(
            username="marine-invalid-credentials",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        data_source = DataSource.objects.create(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
            encrypted_password="invalid-ciphertext",
            connection_status=DataSource.ConnectionStatus.CONNECTED,
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "data-test-connection",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse(
                "data-overview",
                kwargs={"project_id": project.id},
            ),
        )

        data_source.refresh_from_db()

        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.FAILED,
        )
        self.assertIsNotNone(data_source.last_connection_at)

    @patch("apps.data_sources.views.DataSourceService")
    def test_user_cannot_test_another_users_data_source(
        self,
        data_source_service_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-test-connection",
            password="test-password",
        )
        other_user = get_user_model().objects.create_user(
            username="other-test-connection",
            password="test-password",
        )
        project = Project.objects.create(
            owner=other_user,
            name="Other project",
        )
        DataSource.objects.create(
            project=project,
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "data-test-connection",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)
        data_source_service_class.return_value.test_connection.assert_not_called()

    @patch("apps.data_sources.views.DataSourceService")
    def test_test_connection_returns_404_when_data_source_is_missing(
        self,
        data_source_service_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-test-connection",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "data-test-connection",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)
        data_source_service_class.return_value.test_connection.assert_not_called()

    @patch("apps.data_sources.views.DataSourceService")
    def test_test_connection_rejects_get(
        self,
        data_source_service_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-test-connection",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        DataSource.objects.create(
            project=project,
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "data-test-connection",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)
        data_source_service_class.return_value.test_connection.assert_not_called()

    @patch("apps.data_sources.views.DataSourceService")
    def test_archived_project_cannot_test_data_source_connection(
        self,
        data_source_service_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-archived-test-connection",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Archived project",
            status=Project.Status.ARCHIVED,
        )
        DataSource.objects.create(
            project=project,
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "data-test-connection",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse(
                "data-overview",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

        data_source_service_class.return_value.test_connection.assert_not_called()
