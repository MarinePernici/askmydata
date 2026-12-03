from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.catalogs.models import CatalogScope
from apps.data_sources.models import DataSource
from apps.projects.models import Project
from connectors.postgresql import PostgreSQLConnector


@override_settings(PUBLIC_DEMO_MODE=True)
class DemoDataSourceConfigurationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="demo-test-user",
            password="test-password",
        )
        self.project = Project.objects.create(
            owner=self.user,
            name="Demo project",
            description="Original description.",
            status=Project.Status.CONFIGURING,
        )
        self.client.force_login(self.user)

        self.url = reverse(
            "data-source-configure",
            kwargs={"project_id": self.project.id},
        )

        self.payload = {
            "name": "Updated demo project",
            "description": "Updated description.",
            "dataset": "pagila",
        }

        self.server_config = {
            "host": "internal-demo-db",
            "port": 5432,
            "database": "pagila",
            "username": "pagila_readonly",
            "password": "server-secret",
        }

    def _create_existing_source(self):
        data_source = DataSource.objects.create(
            project=self.project,
            demo_dataset_key="pagila",
            host=self.server_config["host"],
            port=self.server_config["port"],
            database=self.server_config["database"],
            username=self.server_config["username"],
            connection_status=DataSource.ConnectionStatus.CONNECTED,
        )
        data_source.set_password(
            self.server_config["password"],
        )
        data_source.save()

        return data_source

    def _create_existing_scope(self):
        return CatalogScope.objects.create(
            project=self.project,
            selected_tables=[
                {
                    "schema": "public",
                    "table": "customer",
                },
            ],
        )

    def _assert_project_unchanged(self):
        self.project.refresh_from_db()

        self.assertEqual(self.project.name, "Demo project")
        self.assertEqual(
            self.project.description,
            "Original description.",
        )
        self.assertEqual(self.project.business_context, "")

    def _assert_source_unchanged(self, data_source):
        data_source.refresh_from_db()

        self.assertEqual(data_source.demo_dataset_key, "pagila")
        self.assertEqual(
            data_source.host,
            self.server_config["host"],
        )
        self.assertEqual(
            data_source.port,
            self.server_config["port"],
        )
        self.assertEqual(
            data_source.database,
            self.server_config["database"],
        )
        self.assertEqual(
            data_source.username,
            self.server_config["username"],
        )
        self.assertEqual(
            data_source.get_password(),
            self.server_config["password"],
        )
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

    def test_demo_form_displays_dataset_selection(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["demo_mode"])
        self.assertTemplateUsed(
            response,
            "projects/project_setup.html",
        )

        project_form = response.context["project_form"]
        data_source_form = response.context["data_source_form"]

        self.assertEqual(
            project_form["name"].value(),
            "Demo project",
        )
        self.assertEqual(
            project_form["description"].value(),
            "Original description.",
        )

        self.assertIn("dataset", data_source_form.fields)

        for dataset in ("eeg", "pagila", "olist", "badminton"):
            self.assertContains(response, f'value="{dataset}"')

        self.assertNotContains(
            response,
            'name="business_context"',
        )

        html = response.content.decode()

        for field in (
            "host",
            "port",
            "database",
            "username",
            "password",
        ):
            with self.subTest(field=field):
                self.assertNotIn(
                    field,
                    data_source_form.fields,
                )
                self.assertContains(
                    response,
                    f'id="demo-{field}"',
                )

                input_attributes = html.split(
                    f'id="demo-{field}"',
                    1,
                )[1].split(">", 1)[0]

                self.assertIn(
                    "disabled",
                    input_attributes,
                )

    def test_existing_dataset_is_preselected_without_credentials(self):
        data_source = self._create_existing_source()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        form = response.context["data_source_form"]

        self.assertEqual(
            form["dataset"].value(),
            "pagila",
        )

        self.assertNotContains(
            response,
            self.server_config["host"],
        )
        self.assertNotContains(
            response,
            self.server_config["username"],
        )
        self.assertNotContains(
            response,
            self.server_config["password"],
        )
        self.assertNotContains(
            response,
            data_source.encrypted_password,
        )

    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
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
    def test_valid_dataset_uses_server_configuration(
        self,
        mock_connection,
        mock_permissions,
        connection_resolver,
    ):
        connection_resolver.return_value = self.server_config

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "host": "attacker.example.com",
                "port": 9999,
                "database": "attacker_db",
                "username": "attacker",
                "password": "attacker-secret",
                "business_context": "Unauthorized context.",
            },
        )

        self._assert_redirect_to_catalog_scope(response)

        data_source = DataSource.objects.get(
            project=self.project,
        )
        self.project.refresh_from_db()

        self.assertEqual(
            self.project.name,
            "Updated demo project",
        )
        self.assertEqual(
            self.project.description,
            "Updated description.",
        )
        self.assertEqual(self.project.business_context, "")
        self.assertEqual(
            self.project.status,
            Project.Status.CONFIGURING,
        )

        self._assert_source_unchanged(data_source)

        self.assertNotEqual(
            data_source.encrypted_password,
            self.server_config["password"],
        )
        self.assertIsNotNone(
            data_source.last_connection_at,
        )

        self.assertEqual(
            Project.objects.filter(owner=self.user).count(),
            1,
        )

        connection_resolver.assert_called_once_with("pagila")
        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
    @patch.object(PostgreSQLConnector, "test_connection")
    def test_unknown_dataset_is_rejected(
        self,
        mock_connection,
        connection_resolver,
    ):
        response = self.client.post(
            self.url,
            {
                **self.payload,
                "dataset": "unknown",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Select a valid choice.")
        self.assertIn(
            "dataset",
            response.context["data_source_form"].errors,
        )
        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )

        self._assert_project_unchanged()

        connection_resolver.assert_not_called()
        mock_connection.assert_not_called()

    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
    @patch.object(PostgreSQLConnector, "test_connection")
    def test_invalid_project_form_does_not_resolve_dataset(
        self,
        mock_connection,
        connection_resolver,
    ):
        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "name": "",
                "dataset": "eeg",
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

        connection_resolver.assert_not_called()
        mock_connection.assert_not_called()

    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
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
    def test_unchanged_dataset_preserves_catalog_scope(
        self,
        mock_connection,
        mock_permissions,
        connection_resolver,
    ):
        connection_resolver.return_value = self.server_config

        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        original_selection = scope.selected_tables

        response = self.client.post(
            self.url,
            self.payload,
        )

        self._assert_redirect_to_catalog_scope(response)

        scope.refresh_from_db()
        self.assertEqual(
            scope.selected_tables,
            original_selection,
        )

        self._assert_source_unchanged(data_source)

        self.project.refresh_from_db()
        self.assertEqual(
            self.project.name,
            "Updated demo project",
        )

        connection_resolver.assert_called_once_with("pagila")
        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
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
    def test_changed_dataset_resets_catalog_scope(
        self,
        mock_connection,
        mock_permissions,
        connection_resolver,
    ):
        data_source = self._create_existing_source()
        self._create_existing_scope()

        connection_resolver.return_value = {
            "host": "internal-demo-db",
            "port": 5432,
            "database": "eeg",
            "username": "eeg_readonly",
            "password": "eeg-server-secret",
        }

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "dataset": "eeg",
            },
        )

        self._assert_redirect_to_catalog_scope(response)

        data_source.refresh_from_db()
        self.project.refresh_from_db()

        self.assertEqual(data_source.demo_dataset_key, "eeg")
        self.assertEqual(data_source.database, "eeg")
        self.assertEqual(data_source.username, "eeg_readonly")
        self.assertEqual(
            data_source.get_password(),
            "eeg-server-secret",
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
        self.assertEqual(
            self.project.name,
            "Updated demo project",
        )
        self.assertEqual(self.project.business_context, "")

        connection_resolver.assert_called_once_with("eeg")
        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=False,
    )
    def test_failed_dataset_change_preserves_configuration(
        self,
        mock_connection,
        connection_resolver,
    ):
        data_source = self._create_existing_source()
        scope = self._create_existing_scope()

        original_selection = scope.selected_tables

        connection_resolver.return_value = {
            "host": "internal-demo-db",
            "port": 5432,
            "database": "eeg",
            "username": "eeg_readonly",
            "password": "eeg-server-secret",
        }

        response = self.client.post(
            self.url,
            {
                **self.payload,
                "dataset": "eeg",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Unable to connect to the data source.",
        )
        self.assertNotContains(response, "eeg-server-secret")

        self._assert_project_unchanged()
        self._assert_source_unchanged(data_source)

        scope.refresh_from_db()
        self.assertEqual(
            scope.selected_tables,
            original_selection,
        )

        connection_resolver.assert_called_once_with("eeg")
        mock_connection.assert_called_once()

    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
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
    def test_non_read_only_demo_source_is_rejected(
        self,
        mock_connection,
        mock_permissions,
        connection_resolver,
    ):
        connection_resolver.return_value = self.server_config

        response = self.client.post(
            self.url,
            self.payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["data_source_form"].non_field_errors())
        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )

        self._assert_project_unchanged()

        connection_resolver.assert_called_once_with("pagila")
        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch("apps.data_sources.views.DataSourceService")
    def test_demo_mode_blocks_connection_retest(
        self,
        data_source_service_class,
    ):
        response = self.client.post(
            reverse(
                "data-test-connection",
                kwargs={"project_id": self.project.id},
            )
        )

        self.assertEqual(response.status_code, 404)
        data_source_service_class.return_value.test_connection.assert_not_called()

    def test_demo_overview_hides_connection_details(self):
        data_source = DataSource.objects.create(
            project=self.project,
            host="internal-secret-host",
            port=5432,
            database="internal-secret-database",
            username="internal-secret-user",
        )
        data_source.set_password("internal-secret-password")
        data_source.save()

        response = self.client.get(
            reverse(
                "data-overview",
                kwargs={"project_id": self.project.id},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "demo-postgresql")

        for secret in (
            "internal-secret-host",
            "internal-secret-database",
            "internal-secret-user",
            "internal-secret-password",
            data_source.encrypted_password,
        ):
            self.assertNotContains(response, secret)

        self.assertNotContains(response, "Test connection")

    @patch("apps.data_sources.views.logger")
    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
    @patch.object(PostgreSQLConnector, "test_connection")
    def test_missing_dataset_password_is_handled_safely(
        self,
        mock_connection,
        connection_resolver,
        logger_mock,
    ):
        connection_resolver.side_effect = ImproperlyConfigured(
            "Missing password configuration for demo dataset: pagila"
        )

        response = self.client.post(
            self.url,
            self.payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "The selected demo dataset is temporarily unavailable.",
        )

        for sensitive_value in (
            "Missing password configuration",
            "DEMO_PAGILA_PASSWORD",
            "ImproperlyConfigured",
        ):
            self.assertNotContains(response, sensitive_value)

        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )

        self._assert_project_unchanged()

        connection_resolver.assert_called_once_with("pagila")
        mock_connection.assert_not_called()
        logger_mock.exception.assert_called_once()

    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=False,
    )
    def test_demo_connection_failure_displays_french_form_error(
        self,
        mock_connection,
        connection_resolver,
    ):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "fr"

        connection_resolver.return_value = self.server_config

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
        self.assertNotContains(response, "internal-demo-db")
        self.assertNotContains(response, "server-secret")
        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )

        self._assert_project_unchanged()

        connection_resolver.assert_called_once_with("pagila")
        mock_connection.assert_called_once()

    @patch("apps.data_sources.views.logger")
    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
    )
    @patch.object(PostgreSQLConnector, "test_connection")
    def test_unavailable_dataset_displays_french_form_error(
        self,
        mock_connection,
        connection_resolver,
        logger_mock,
    ):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "fr"

        connection_resolver.side_effect = ImproperlyConfigured(
            "Missing password configuration for demo dataset: pagila"
        )

        response = self.client.post(
            self.url,
            self.payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Le jeu de données de démonstration sélectionné est temporairement indisponible.",
        )
        self.assertNotContains(
            response,
            "The selected demo dataset is temporarily unavailable.",
        )
        self.assertNotContains(
            response,
            "Missing password configuration",
        )
        self.assertNotContains(response, "DEMO_PAGILA_PASSWORD")
        self.assertNotContains(response, "ImproperlyConfigured")
        self.assertFalse(
            DataSource.objects.filter(
                project=self.project,
            ).exists()
        )

        self._assert_project_unchanged()

        connection_resolver.assert_called_once_with("pagila")
        mock_connection.assert_not_called()
        logger_mock.exception.assert_called_once()
