from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.html import escape

from apps.authentication.models import DailyUsage
from apps.catalogs.exceptions import (
    CatalogNotReadyError,
    CatalogScopeNotConfiguredError,
    DataSourceNotConfiguredError,
)
from apps.catalogs.models import CatalogScope, KnowledgeCatalog
from apps.data_sources.exceptions import DataSourceConfigurationError
from apps.data_sources.models import DataSource
from apps.projects.models import Project
from catalog.types import (
    KnowledgeCatalog as DomainKnowledgeCatalog,
)
from catalog.types import (
    SemanticMetadata,
    TableMetadata,
)
from config.demo_datasets import DEMO_DATASETS
from connectors.types import ColumnMetadata


class CatalogScopeViewTests(TestCase):
    def test_user_cannot_access_catalog_scope_for_another_users_project(self):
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
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

    @patch("apps.catalogs.views.CatalogScopeService")
    def test_user_can_access_catalog_scope_for_own_project(
        self,
        catalog_scope_service_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )

        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        DataSource.objects.create(project=project)

        catalog_scope_service_class.return_value.discover_available_tables.return_value = {}

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Create project")
        self.assertContains(response, "Data selection")

    @patch("apps.catalogs.views.CatalogScopeService")
    def test_catalog_scope_displays_discovered_tables(
        self,
        catalog_scope_service_class,
    ):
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

        catalog_scope_service_class.return_value.discover_available_tables.return_value = {
            "sales": ["customers", "orders"],
        }

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "sales.customers")
        self.assertContains(response, "sales.orders")

    def test_catalog_scope_without_data_source_displays_configuration_message(self):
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
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Configure a data source before selecting tables.",
        )

    @patch(
        "apps.catalogs.scope_service.CatalogScopeService.discover_available_tables",
        return_value={
            "sales": ["customers", "orders"],
        },
    )
    def test_user_can_save_catalog_scope_selection(
        self,
        discover_available_tables,
    ):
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

        response = self.client.post(
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
            data={
                "tables": [
                    "sales.customers",
                    "sales.orders",
                ],
            },
        )

        self.assertEqual(response.status_code, 302)

        project.refresh_from_db()

        self.assertEqual(
            project.catalog_scope.selected_tables,
            [
                {"schema": "sales", "table": "customers"},
                {"schema": "sales", "table": "orders"},
            ],
        )
        self.assertEqual(
            response.url,
            reverse(
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            ),
        )

    @patch("apps.catalogs.views.CatalogScopeService")
    def test_archived_project_cannot_access_catalog_scope_post(
        self,
        catalog_scope_service_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-archived-catalog-scope",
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
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
            data={
                "tables": [
                    "sales.customers",
                    "sales.orders",
                ],
            },
        )

        self.assertRedirects(
            response,
            reverse(
                "project-detail",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

        catalog_scope_service_class.return_value.discover_available_tables.assert_not_called()
        catalog_scope_service_class.return_value.save_selection.assert_not_called()

    @patch("apps.catalogs.views.CatalogScopeService")
    def test_ready_project_cannot_access_catalog_scope(
        self,
        catalog_scope_service_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-ready-catalog-scope",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Ready project",
            status=Project.Status.READY,
        )
        DataSource.objects.create(
            project=project,
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse(
                "project-detail",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

        catalog_scope_service_class.return_value.discover_available_tables.assert_not_called()
        catalog_scope_service_class.return_value.save_selection.assert_not_called()

    @patch(
        "apps.catalogs.scope_service.CatalogScopeService.discover_available_tables",
        return_value={
            "sales": ["customers", "orders"],
        },
    )
    def test_user_cannot_save_table_outside_discovered_tables(
        self,
        discover_available_tables,
    ):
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

        response = self.client.post(
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
            data={
                "tables": [
                    "sales.customers",
                    "secret.admin_users",
                ],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Invalid table selection.",
        )

        self.assertFalse(
            hasattr(project, "catalog_scope"),
        )

    @patch(
        "apps.catalogs.scope_service.CatalogScopeService.discover_available_tables",
        return_value={
            "sales": ["customers", "orders"],
        },
    )
    def test_catalog_scope_marks_saved_tables_as_selected(
        self,
        discover_available_tables,
    ):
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

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {"schema": "sales", "table": "orders"},
            ],
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'value="sales.orders"',
        )
        self.assertContains(
            response,
            "checked",
        )

    @patch("apps.catalogs.views.create_catalog_service")
    def test_user_can_build_catalog_for_own_project(
        self,
        create_catalog_service_mock,
    ):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )

        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse(
                "conversation-list",
                kwargs={"project_id": project.id},
            ),
        )

        create_catalog_service_mock.return_value.build_for_project.assert_called_once_with(
            project
        )

    @patch("apps.catalogs.views.create_catalog_service")
    def test_archived_project_cannot_build_catalog(
        self,
        create_catalog_service_mock,
    ):
        user = get_user_model().objects.create_user(
            username="marine-archived-catalog-build",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Archived project",
            status=Project.Status.ARCHIVED,
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse(
                "project-detail",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

        create_catalog_service_mock.return_value.build_for_project.assert_not_called()

    @patch("apps.catalogs.views.create_catalog_service")
    def test_ready_project_cannot_build_catalog(
        self,
        create_catalog_service_mock,
    ):
        user = get_user_model().objects.create_user(
            username="marine-ready-catalog-build",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Ready project",
            status=Project.Status.READY,
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse(
                "project-detail",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

        create_catalog_service_mock.return_value.build_for_project.assert_not_called()

    @patch("apps.catalogs.views.create_catalog_service")
    def test_user_cannot_build_catalog_for_another_users_project(
        self,
        create_catalog_service_mock,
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

        response = self.client.post(
            reverse(
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)
        create_catalog_service_mock.return_value.build_for_project.assert_not_called()

    @patch("apps.catalogs.views.create_catalog_service")
    def test_catalog_build_rejects_get(
        self,
        create_catalog_service_mock,
    ):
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
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)
        create_catalog_service_mock.return_value.build_for_project.assert_not_called()

    @patch("apps.catalogs.views.create_catalog_service")
    def test_catalog_build_displays_error_when_scope_is_not_configured(
        self,
        create_catalog_service_mock,
    ):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        create_catalog_service_mock.return_value.build_for_project.side_effect = (
            CatalogScopeNotConfiguredError("Project has no catalog scope.")
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 302)

        response = self.client.get(response["Location"])

        self.assertContains(
            response,
            "Select the project data before building the catalog.",
        )

    @patch("apps.catalogs.views.create_catalog_service")
    def test_catalog_build_displays_error_when_data_source_is_not_configured(
        self,
        create_catalog_service_mock,
    ):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        create_catalog_service_mock.return_value.build_for_project.side_effect = (
            DataSourceNotConfiguredError("Project has no data source.")
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 302)

        response = self.client.get(response["Location"])

        self.assertContains(
            response,
            "Configure a data source before building the catalog.",
        )

    @patch("apps.catalogs.views.create_catalog_service")
    def test_catalog_build_redirects_when_configuration_is_invalid(
        self,
        create_catalog_service_mock,
    ):
        user = get_user_model().objects.create_user(
            username="marine-invalid-build",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        create_catalog_service_mock.return_value.build_for_project.side_effect = (
            DataSourceConfigurationError("Unable to decrypt data source credentials.")
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
            follow=True,
        )

        self.assertRedirects(
            response,
            reverse(
                "data-source-configure",
                kwargs={"project_id": project.id},
            ),
        )
        self.assertContains(
            response,
            "The data source configuration is invalid. "
            "Configure the data source again.",
        )
        self.assertNotContains(
            response,
            "Unable to decrypt data source credentials.",
        )

    @patch("apps.catalogs.views.logger")
    @patch("apps.catalogs.views.create_catalog_service")
    def test_catalog_build_displays_generic_error_on_unexpected_failure(
        self,
        create_catalog_service_mock,
        logger,
    ):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        create_catalog_service_mock.return_value.build_for_project.side_effect = (
            RuntimeError("database connection details")
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 302)

        response = self.client.get(response["Location"])

        self.assertContains(
            response,
            "Unable to build the catalog.",
        )
        self.assertNotContains(
            response,
            "database connection details",
        )

        logger.exception.assert_called_once_with(
            "Unexpected catalog build failure.",
            extra={
                "event": "catalog.build_failed",
                "project_id": project.id,
            },
        )

    @override_settings(
        PUBLIC_DEMO_MODE=True,
        DEMO_MAX_DAILY_CATALOG_BUILDS=1,
    )
    @patch("apps.catalogs.views.create_catalog_service")
    def test_public_demo_shares_catalog_build_and_regeneration_limit(
        self,
        create_catalog_service_mock,
    ):
        user = get_user_model().objects.create_user(
            username="demo-user",
            password="test-password",
        )

        project = Project.objects.create(
            owner=user,
            name="Demo project",
        )

        self.client.force_login(user)

        build_url = reverse(
            "catalog-build",
            kwargs={"project_id": project.id},
        )

        response = self.client.post(build_url)

        self.assertEqual(response.status_code, 302)
        create_catalog_service_mock.assert_called_once()

        response = self.client.post(build_url)

        self.assertEqual(response.status_code, 302)
        create_catalog_service_mock.assert_called_once()

        project.status = Project.Status.READY
        project.save(update_fields=["status"])

        response = self.client.post(
            reverse(
                "catalog-regenerate",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 302)
        create_catalog_service_mock.assert_called_once()
        create_catalog_service_mock.return_value.build_for_project.assert_called_once()

        usage = DailyUsage.objects.get(user=user)
        self.assertEqual(usage.catalog_count, 1)

    @override_settings(
        PUBLIC_DEMO_MODE=True,
        DEMO_MAX_DAILY_CATALOG_BUILDS=1,
    )
    @patch("apps.catalogs.views.create_catalog_service")
    def test_public_demo_counts_failed_catalog_build_attempt(
        self,
        create_catalog_service_mock,
    ):
        user = get_user_model().objects.create_user(
            username="demo-user",
            password="test-password",
        )

        project = Project.objects.create(
            owner=user,
            name="Demo project",
        )

        self.client.force_login(user)

        create_catalog_service_mock.return_value.build_for_project.side_effect = (
            RuntimeError("Unexpected catalog failure")
        )

        response = self.client.post(
            reverse(
                "catalog-build",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 302)
        create_catalog_service_mock.return_value.build_for_project.assert_called_once()

        usage = DailyUsage.objects.get(user=user)
        self.assertEqual(usage.catalog_count, 1)

    @override_settings(PUBLIC_DEMO_MODE=False)
    def test_catalog_scope_redirects_when_credentials_are_invalid(self):
        user = get_user_model().objects.create_user(
            username="marine-invalid-scope",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        DataSource.objects.create(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
            encrypted_password="invalid-ciphertext",
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
            follow=True,
        )

        self.assertRedirects(
            response,
            reverse(
                "data-source-configure",
                kwargs={"project_id": project.id},
            ),
        )
        self.assertContains(
            response,
            "The data source configuration is invalid. "
            "Configure the data source again.",
        )
        self.assertNotContains(response, "invalid-ciphertext")
        self.assertNotContains(
            response,
            "Unable to decrypt data source credentials.",
        )


@override_settings(PUBLIC_DEMO_MODE=False)
@patch(
    "apps.catalogs.scope_service.CatalogScopeService.discover_available_tables",
    return_value={
        "sales": ["customers", "orders"],
    },
)
class CatalogSetupBusinessContextViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="catalog-setup-user",
            password="test-password",
        )

        self.project = Project.objects.create(
            owner=self.user,
            name="Catalog setup project",
            status=Project.Status.CONFIGURING,
            business_context="Original business context.",
        )

        self.data_source = DataSource.objects.create(
            project=self.project,
        )

        self.scope = CatalogScope.objects.create(
            project=self.project,
            selected_tables=[
                {"schema": "sales", "table": "customers"},
            ],
        )

        self.client.force_login(self.user)

        self.url = reverse(
            "catalog-scope",
            kwargs={"project_id": self.project.id},
        )

    def _assert_configuration_unchanged(self):
        self.project.refresh_from_db()
        self.scope.refresh_from_db()

        self.assertEqual(
            self.project.business_context,
            "Original business context.",
        )
        self.assertEqual(
            self.scope.selected_tables,
            [
                {"schema": "sales", "table": "customers"},
            ],
        )

    def _assert_redirect_to_confirmation(self, response):
        self.assertRedirects(
            response,
            reverse(
                "catalog-confirmation",
                kwargs={"project_id": self.project.id},
            ),
            fetch_redirect_response=False,
        )

    def test_catalog_setup_prefills_saved_context_and_tables(
        self,
        discover_available_tables,
    ):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "catalogs/scope.html",
        )

        form = response.context["business_context_form"]

        self.assertEqual(
            form["business_context"].value(),
            "Original business context.",
        )
        self.assertEqual(
            response.context["selected_tables"],
            {"sales.customers"},
        )
        self.assertContains(
            response,
            'name="business_context"',
        )
        self.assertContains(
            response,
            'maxlength="2000"',
        )

        html = response.content.decode()
        form_html = html.split(
            '<form method="post" class="wizard-form">',
            1,
        )[1].split("</form>", 1)[0]

        self.assertIn(
            'name="business_context"',
            form_html,
        )
        self.assertLess(
            form_html.index('name="business_context"'),
            form_html.index('name="tables"'),
        )

    def test_catalog_setup_saves_context_and_selection(
        self,
        discover_available_tables,
    ):
        business_context = (
            "This dataset contains sales data.\n"
            "Customers and orders are distinct entities."
        )

        response = self.client.post(
            self.url,
            {
                "business_context": business_context,
                "tables": ["sales.orders"],
            },
        )

        self._assert_redirect_to_confirmation(response)

        self.project.refresh_from_db()
        self.scope.refresh_from_db()

        self.assertEqual(
            self.project.business_context,
            business_context,
        )
        self.assertEqual(
            self.scope.selected_tables,
            [
                {"schema": "sales", "table": "orders"},
            ],
        )

    def test_catalog_setup_accepts_empty_context(
        self,
        discover_available_tables,
    ):
        response = self.client.post(
            self.url,
            {
                "business_context": "",
                "tables": ["sales.orders"],
            },
        )

        self._assert_redirect_to_confirmation(response)

        self.project.refresh_from_db()
        self.scope.refresh_from_db()

        self.assertEqual(self.project.business_context, "")
        self.assertEqual(
            self.scope.selected_tables,
            [
                {"schema": "sales", "table": "orders"},
            ],
        )

    def test_catalog_setup_accepts_maximum_context_length(
        self,
        discover_available_tables,
    ):
        business_context = "a" * 2000

        response = self.client.post(
            self.url,
            {
                "business_context": business_context,
                "tables": ["sales.orders"],
            },
        )

        self._assert_redirect_to_confirmation(response)

        self.project.refresh_from_db()

        self.assertEqual(
            self.project.business_context,
            business_context,
        )

    def test_catalog_setup_rejects_context_exceeding_maximum_length(
        self,
        discover_available_tables,
    ):
        business_context = "a" * 2001

        response = self.client.post(
            self.url,
            {
                "business_context": business_context,
                "tables": ["sales.orders"],
            },
        )

        self.assertEqual(response.status_code, 200)

        form = response.context["business_context_form"]

        self.assertIn(
            "business_context",
            form.errors,
        )
        self.assertEqual(
            form["business_context"].value(),
            business_context,
        )
        self.assertEqual(
            response.context["selected_tables"],
            {"sales.orders"},
        )

        self._assert_configuration_unchanged()

    def test_catalog_setup_rejects_empty_selection(
        self,
        discover_available_tables,
    ):
        response = self.client.post(
            self.url,
            {
                "business_context": "Updated context.",
                "tables": [],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Select at least one table.",
        )

        self._assert_configuration_unchanged()

    def test_catalog_setup_rejects_unauthorized_table(
        self,
        discover_available_tables,
    ):
        response = self.client.post(
            self.url,
            {
                "business_context": "Updated context.",
                "tables": [
                    "sales.orders",
                    "secret.admin_users",
                ],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Invalid table selection.",
        )

        self._assert_configuration_unchanged()

    def test_catalog_setup_rejects_malformed_table_selection(
        self,
        discover_available_tables,
    ):
        for value in ("orders", ".orders", "sales.", ""):
            with self.subTest(value=value):
                response = self.client.post(
                    self.url,
                    {
                        "business_context": "Updated context.",
                        "tables": [
                            "sales.orders",
                            value,
                        ],
                    },
                )

                self.assertEqual(response.status_code, 200)
                self.assertContains(
                    response,
                    "Invalid table selection.",
                )

                self._assert_configuration_unchanged()

    def test_catalog_setup_deduplicates_and_sorts_selection(
        self,
        discover_available_tables,
    ):
        response = self.client.post(
            self.url,
            {
                "business_context": "Updated context.",
                "tables": [
                    "sales.orders",
                    "sales.customers",
                    "sales.orders",
                ],
            },
        )

        self._assert_redirect_to_confirmation(response)

        self.scope.refresh_from_db()

        self.assertEqual(
            self.scope.selected_tables,
            [
                {"schema": "sales", "table": "customers"},
                {"schema": "sales", "table": "orders"},
            ],
        )

    def test_catalog_setup_rolls_back_selection_when_context_save_fails(
        self,
        discover_available_tables,
    ):
        with (
            patch.object(
                Project,
                "save",
                side_effect=RuntimeError(
                    "Simulated persistence failure.",
                ),
            ),
            self.assertRaisesMessage(
                RuntimeError,
                "Simulated persistence failure.",
            ),
        ):
            self.client.post(
                self.url,
                {
                    "business_context": "Updated context.",
                    "tables": ["sales.orders"],
                },
            )

        self._assert_configuration_unchanged()


@override_settings(PUBLIC_DEMO_MODE=True)
@patch(
    "apps.catalogs.scope_service.CatalogScopeService.discover_available_tables",
    return_value={
        "public": ["customer", "payment"],
    },
)
class DemoCatalogSetupBusinessContextViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="demo-catalog-setup-user",
            password="test-password",
        )

        self.project = Project.objects.create(
            owner=self.user,
            name="Demo catalog setup project",
            status=Project.Status.CONFIGURING,
        )

        self.data_source = DataSource.objects.create(
            project=self.project,
            demo_dataset_key="pagila",
        )

        self.client.force_login(self.user)

        self.url = reverse(
            "catalog-scope",
            kwargs={"project_id": self.project.id},
        )

    def _assert_redirect_to_confirmation(self, response):
        self.assertRedirects(
            response,
            reverse(
                "catalog-confirmation",
                kwargs={"project_id": self.project.id},
            ),
            fetch_redirect_response=False,
        )

    def test_demo_catalog_setup_displays_predefined_context(
        self,
        discover_available_tables,
    ):
        for dataset_key, dataset in DEMO_DATASETS.items():
            with self.subTest(dataset=dataset_key):
                self.data_source.demo_dataset_key = dataset_key
                self.data_source.save(
                    update_fields=["demo_dataset_key"],
                )

                response = self.client.get(self.url)

                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["demo_mode"])
                self.assertEqual(
                    response.context["business_context"],
                    dataset.business_context,
                )
                self.assertContains(
                    response,
                    escape(dataset.business_context),
                )
                self.assertNotContains(
                    response,
                    'name="business_context"',
                )
                self.assertNotIn(
                    "business_context",
                    response.context["business_context_form"].fields,
                )

                html = response.content.decode()

                textarea_attributes = html.split(
                    'id="id_demo_business_context"',
                    1,
                )[1].split(">", 1)[0]

                self.assertIn(
                    "readonly",
                    textarea_attributes,
                )

    def test_demo_catalog_setup_saves_selection_without_context(
        self,
        discover_available_tables,
    ):
        response = self.client.post(
            self.url,
            {
                "tables": ["public.customer"],
            },
        )

        self._assert_redirect_to_confirmation(response)

        self.project.refresh_from_db()

        self.assertEqual(self.project.business_context, "")
        self.assertEqual(
            self.project.catalog_scope.selected_tables,
            [
                {"schema": "public", "table": "customer"},
            ],
        )

    def test_demo_catalog_setup_ignores_forged_context(
        self,
        discover_available_tables,
    ):
        for forged_context in (
            "Unauthorized business context.",
            "a" * 2001,
        ):
            with self.subTest(context_length=len(forged_context)):
                response = self.client.post(
                    self.url,
                    {
                        "business_context": forged_context,
                        "tables": ["public.payment"],
                    },
                )

                self._assert_redirect_to_confirmation(response)

                self.project.refresh_from_db()

                scope = CatalogScope.objects.get(
                    project=self.project,
                )

                self.assertEqual(
                    self.project.business_context,
                    "",
                )
                self.assertEqual(
                    scope.selected_tables,
                    [
                        {"schema": "public", "table": "payment"},
                    ],
                )

    def test_demo_catalog_setup_rejects_invalid_selection(
        self,
        discover_available_tables,
    ):
        scope = CatalogScope.objects.create(
            project=self.project,
            selected_tables=[
                {"schema": "public", "table": "customer"},
            ],
        )

        response = self.client.post(
            self.url,
            {
                "business_context": "Unauthorized context.",
                "tables": ["secret.admin_users"],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Invalid table selection.",
        )

        self.project.refresh_from_db()
        scope.refresh_from_db()

        self.assertEqual(self.project.business_context, "")
        self.assertEqual(
            scope.selected_tables,
            [
                {"schema": "public", "table": "customer"},
            ],
        )


class CatalogConfirmationViewTests(TestCase):
    @patch(
        "apps.catalogs.scope_service.CatalogScopeService.discover_available_tables",
        return_value={
            "sales": ["customers", "orders", "payments"],
        },
    )
    def test_user_can_access_catalog_confirmation_for_own_project(
        self,
        discover_available_tables,
    ):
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
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["project"], project)
        self.assertEqual(response.context["data_source"], data_source)
        self.assertEqual(
            response.context["selected_tables"],
            [
                {"schema": "sales", "table": "customers"},
                {"schema": "sales", "table": "orders"},
            ],
        )
        self.assertEqual(
            response.context["available_tables_count"],
            3,
        )
        discover_available_tables.assert_called_once_with(project)

    def test_ready_project_cannot_access_catalog_confirmation(self):
        user = get_user_model().objects.create_user(
            username="marine-ready-catalog-confirmation",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Ready project",
            status=Project.Status.READY,
        )

        DataSource.objects.create(
            project=project,
        )

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {"schema": "sales", "table": "customers"},
            ],
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse(
                "project-detail",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

    def test_catalog_confirmation_redirects_when_data_source_is_missing(self):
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
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse(
                "data-source-configure",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

    def test_catalog_confirmation_redirects_when_scope_is_missing(self):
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
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

    def test_user_cannot_access_catalog_confirmation_for_another_users_project(self):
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
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

    @override_settings(PUBLIC_DEMO_MODE=True)
    @patch(
        "apps.catalogs.scope_service.CatalogScopeService.discover_available_tables",
        return_value={"public": ["customers"]},
    )
    def test_demo_confirmation_hides_connection_details(
        self,
        discover_available_tables,
    ):
        user = get_user_model().objects.create_user(
            username="demo-confirmation-user",
            password="test-password",
        )

        project = Project.objects.create(
            owner=user,
            name="Demo project",
            business_context="Unauthorized custom context.",
        )

        DataSource.objects.create(
            project=project,
            demo_dataset_key="pagila",
            host="internal-secret-host",
            database="internal-secret-database",
            username="pagila_readonly",
        )

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {"schema": "public", "table": "customers"},
            ],
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["demo_mode"])
        self.assertContains(response, "demo-postgresql")
        self.assertContains(response, "Demo dataset")
        self.assertNotContains(response, "internal-secret-host")
        self.assertNotContains(response, "internal-secret-database")

        expected_context = DEMO_DATASETS["pagila"].business_context

        self.assertEqual(
            response.context["business_context"],
            expected_context,
        )
        self.assertContains(
            response,
            "Business context",
        )
        self.assertContains(
            response,
            expected_context,
            html=True,
        )
        self.assertNotContains(
            response,
            "Unauthorized custom context.",
        )

        discover_available_tables.assert_called_once_with(project)

    @override_settings(PUBLIC_DEMO_MODE=False)
    @patch(
        "apps.catalogs.scope_service.CatalogScopeService.discover_available_tables",
        return_value={"public": ["customers"]},
    )
    def test_standard_confirmation_displays_connection_details(
        self,
        discover_available_tables,
    ):
        user = get_user_model().objects.create_user(
            username="standard-confirmation-user",
            password="test-password",
        )

        project = Project.objects.create(
            owner=user,
            name="Standard project",
            business_context="This dataset contains customer orders.",
        )

        DataSource.objects.create(
            project=project,
            host="standard-db-host",
            database="standard-database",
            username="readonly",
        )

        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {"schema": "public", "table": "customers"},
            ],
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["demo_mode"])
        self.assertContains(response, "standard-db-host")
        self.assertContains(response, "standard-database")
        self.assertNotContains(response, "demo-postgresql")
        self.assertEqual(
            response.context["business_context"],
            project.business_context,
        )
        self.assertContains(
            response,
            "Business context",
        )
        self.assertContains(
            response,
            project.business_context,
        )

        discover_available_tables.assert_called_once_with(project)

    @override_settings(PUBLIC_DEMO_MODE=False)
    def test_catalog_confirmation_redirects_when_credentials_are_invalid(self):
        user = get_user_model().objects.create_user(
            username="marine-invalid-confirmation",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        DataSource.objects.create(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
            encrypted_password="invalid-ciphertext",
        )
        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {"schema": "sales", "table": "customers"},
            ],
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            ),
            follow=True,
        )

        self.assertRedirects(
            response,
            reverse(
                "data-source-configure",
                kwargs={"project_id": project.id},
            ),
        )
        self.assertContains(
            response,
            "The data source configuration is invalid. "
            "Configure the data source again.",
        )
        self.assertNotContains(response, "invalid-ciphertext")
        self.assertNotContains(
            response,
            "Unable to decrypt data source credentials.",
        )

    @override_settings(PUBLIC_DEMO_MODE=False)
    @patch(
        "apps.catalogs.scope_service.CatalogScopeService.discover_available_tables",
        return_value={"public": ["customers"]},
    )
    def test_confirmation_hides_empty_business_context(
        self,
        discover_available_tables,
    ):
        user = get_user_model().objects.create_user(
            username="empty-context-confirmation",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        DataSource.objects.create(project=project)
        CatalogScope.objects.create(
            project=project,
            selected_tables=[
                {"schema": "public", "table": "customers"},
            ],
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-confirmation",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["business_context"], "")
        self.assertNotContains(response, "Business context")


class CatalogDetailViewTests(TestCase):
    @patch("apps.catalogs.views.CatalogReader")
    def test_user_can_access_ready_catalog_for_own_project(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-catalog-detail",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
            business_context="Pending business context.",
        )
        catalog_model = KnowledgeCatalog.objects.create(
            project=project,
            status=KnowledgeCatalog.Status.READY,
            version=1,
        )
        catalog = DomainKnowledgeCatalog(
            tables=(),
            business_context="Active catalog business context.",
        )

        catalog_reader_class.return_value.get_current.return_value = catalog

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-detail",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["project"], project)
        self.assertEqual(response.context["catalog_model"], catalog_model)
        self.assertEqual(response.context["catalog"], catalog)
        self.assertContains(
            response,
            "Business context",
        )
        self.assertContains(
            response,
            "Active catalog business context.",
        )
        self.assertNotContains(
            response,
            "Pending business context.",
        )

        catalog_reader_class.return_value.get_current.assert_called_once_with(project)

    @patch("apps.catalogs.views.CatalogReader")
    def test_catalog_detail_is_available_when_catalog_is_not_ready(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-catalog-not-ready",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        catalog_model = KnowledgeCatalog.objects.create(
            project=project,
            status=KnowledgeCatalog.Status.BUILDING,
        )

        catalog_reader_class.return_value.get_current.side_effect = (
            CatalogNotReadyError("Project knowledge catalog is not ready.")
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-detail",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["catalog_model"], catalog_model)
        self.assertIsNone(response.context["catalog"])

    @patch("apps.catalogs.views.CatalogReader")
    def test_catalog_detail_is_available_when_catalog_does_not_exist(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-catalog-missing",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-detail",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["catalog_model"])
        self.assertIsNone(response.context["catalog"])

        catalog_reader_class.return_value.get_current.assert_not_called()

    @patch("apps.catalogs.views.CatalogReader")
    def test_user_cannot_access_catalog_for_another_users_project(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-catalog-detail",
            password="test-password",
        )
        other_user = get_user_model().objects.create_user(
            username="other-catalog-user",
            password="test-password",
        )
        project = Project.objects.create(
            owner=other_user,
            name="Other project",
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-detail",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)
        catalog_reader_class.return_value.get_current.assert_not_called()

    @patch("apps.catalogs.views.CatalogReader")
    def test_catalog_detail_displays_catalog_metrics(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-catalog-metrics",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        KnowledgeCatalog.objects.create(
            project=project,
            status=KnowledgeCatalog.Status.READY,
            version=1,
        )

        catalog = DomainKnowledgeCatalog(
            tables=(
                TableMetadata(
                    schema="sales",
                    name="customers",
                    columns=(
                        ColumnMetadata(
                            name="id",
                            data_type="integer",
                            nullable=False,
                            default=None,
                        ),
                        ColumnMetadata(
                            name="email",
                            data_type="text",
                            nullable=False,
                            default=None,
                        ),
                    ),
                    relationships=(),
                    semantic_metadata=SemanticMetadata(
                        description="Customer accounts.",
                        business_synonyms=("customer", "client"),
                    ),
                ),
                TableMetadata(
                    schema="sales",
                    name="orders",
                    columns=(
                        ColumnMetadata(
                            name="id",
                            data_type="integer",
                            nullable=False,
                            default=None,
                        ),
                    ),
                    relationships=(),
                    semantic_metadata=SemanticMetadata(
                        description="Customer orders.",
                        business_synonyms=("order",),
                    ),
                ),
            ),
        )

        catalog_reader_class.return_value.get_current.return_value = catalog

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-detail",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.context["tables_count"], 2)
        self.assertEqual(response.context["columns_count"], 3)
        self.assertEqual(response.context["business_synonyms_count"], 3)
        self.assertEqual(
            response.context["selected_table"],
            catalog.tables[0],
        )

    @patch("apps.catalogs.views.CatalogReader")
    def test_catalog_detail_selects_requested_table(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-catalog-selection",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        KnowledgeCatalog.objects.create(
            project=project,
            status=KnowledgeCatalog.Status.READY,
            version=1,
        )

        customers = TableMetadata(
            schema="sales",
            name="customers",
            columns=(),
            relationships=(),
            semantic_metadata=None,
        )
        orders = TableMetadata(
            schema="sales",
            name="orders",
            columns=(),
            relationships=(),
            semantic_metadata=None,
        )

        catalog = DomainKnowledgeCatalog(
            tables=(customers, orders),
        )

        catalog_reader_class.return_value.get_current.return_value = catalog

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-detail",
                kwargs={"project_id": project.id},
            ),
            {"table": "sales.orders"},
        )

        self.assertEqual(
            response.context["selected_table"],
            orders,
        )

    @patch("apps.catalogs.views.CatalogReader")
    def test_archived_project_disables_regenerate_catalog(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="marine-archived-catalog",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Archived project",
            status=Project.Status.ARCHIVED,
        )
        KnowledgeCatalog.objects.create(
            project=project,
            status=KnowledgeCatalog.Status.READY,
            version=1,
        )

        catalog_reader_class.return_value.get_current.return_value = (
            DomainKnowledgeCatalog(tables=())
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-detail",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Regenerate catalog")
        self.assertContains(response, "disabled")

    @patch("apps.catalogs.views.CatalogReader")
    def test_catalog_detail_hides_empty_business_context(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="empty-catalog-context",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
            business_context="Pending business context.",
        )
        KnowledgeCatalog.objects.create(
            project=project,
            status=KnowledgeCatalog.Status.READY,
            version=1,
        )

        catalog_reader_class.return_value.get_current.return_value = (
            DomainKnowledgeCatalog(tables=())
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-detail",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Business context")
        self.assertNotContains(response, "Pending business context.")

    @patch("apps.catalogs.views.CatalogReader")
    def test_catalog_detail_escapes_business_context_html(
        self,
        catalog_reader_class,
    ):
        user = get_user_model().objects.create_user(
            username="catalog-context-html",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="My project",
        )
        KnowledgeCatalog.objects.create(
            project=project,
            status=KnowledgeCatalog.Status.READY,
            version=1,
        )

        catalog_reader_class.return_value.get_current.return_value = (
            DomainKnowledgeCatalog(
                tables=(),
                business_context="<script>alert(1)</script>",
            )
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "catalog-detail",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response,
            "<script>alert(1)</script>",
        )
        self.assertContains(
            response,
            "&lt;script&gt;alert(1)&lt;/script&gt;",
        )


@patch("apps.catalogs.views.create_catalog_service")
class CatalogRegenerateViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="catalog-regenerate-user",
            password="password",
        )
        self.client.force_login(self.user)

        self.project = Project.objects.create(
            owner=self.user,
            name="Catalog regenerate project",
        )

    def test_regenerate_catalog_calls_service_and_redirects_to_catalog(
        self,
        create_catalog_service_mock,
    ):
        response = self.client.post(
            reverse(
                "catalog-regenerate",
                kwargs={"project_id": self.project.id},
            )
        )

        self.assertRedirects(
            response,
            reverse(
                "catalog-detail",
                kwargs={"project_id": self.project.id},
            ),
        )

        create_catalog_service_mock.return_value.build_for_project.assert_called_once_with(
            self.project
        )

    def test_regenerate_catalog_rejects_get(
        self,
        create_catalog_service_mock,
    ):
        response = self.client.get(
            reverse(
                "catalog-regenerate",
                kwargs={"project_id": self.project.id},
            )
        )

        self.assertEqual(response.status_code, 404)
        create_catalog_service_mock.return_value.build_for_project.assert_not_called()

    def test_regenerate_catalog_returns_404_for_another_users_project(
        self,
        create_catalog_service_mock,
    ):
        other_user = get_user_model().objects.create_user(
            username="other-catalog-user",
            password="password",
        )
        other_project = Project.objects.create(
            owner=other_user,
            name="Other project",
        )

        response = self.client.post(
            reverse(
                "catalog-regenerate",
                kwargs={"project_id": other_project.id},
            )
        )

        self.assertEqual(response.status_code, 404)
        create_catalog_service_mock.return_value.build_for_project.assert_not_called()

    def test_regenerate_catalog_redirects_to_catalog_when_configuration_is_missing(
        self,
        create_catalog_service_mock,
    ):
        create_catalog_service_mock.return_value.build_for_project.side_effect = (
            DataSourceNotConfiguredError("Data source is not configured.")
        )

        response = self.client.post(
            reverse(
                "catalog-regenerate",
                kwargs={"project_id": self.project.id},
            )
        )

        self.assertRedirects(
            response,
            reverse(
                "catalog-detail",
                kwargs={"project_id": self.project.id},
            ),
        )

    def test_archived_project_cannot_regenerate_catalog(
        self,
        create_catalog_service_mock,
    ):
        self.project.status = Project.Status.ARCHIVED
        self.project.save(update_fields=["status"])

        response = self.client.post(
            reverse(
                "catalog-regenerate",
                kwargs={"project_id": self.project.id},
            )
        )

        self.assertRedirects(
            response,
            reverse(
                "catalog-detail",
                kwargs={"project_id": self.project.id},
            ),
        )

        create_catalog_service_mock.return_value.build_for_project.assert_not_called()

    @patch("apps.catalogs.views.logger")
    def test_regenerate_catalog_displays_generic_error_on_unexpected_failure(
        self,
        logger,
        create_catalog_service_mock,
    ):
        create_catalog_service_mock.return_value.build_for_project.side_effect = (
            RuntimeError("database connection details")
        )

        response = self.client.post(
            reverse(
                "catalog-regenerate",
                kwargs={"project_id": self.project.id},
            )
        )

        self.assertEqual(response.status_code, 302)

        response = self.client.get(response["Location"])

        self.assertContains(
            response,
            "Unable to regenerate the catalog.",
        )
        self.assertNotContains(
            response,
            "database connection details",
        )

        logger.exception.assert_called_once_with(
            "Unexpected catalog regeneration failure.",
            extra={
                "event": "catalog.regeneration_failed",
                "project_id": self.project.id,
            },
        )

    @override_settings(
        PUBLIC_DEMO_MODE=True,
        DEMO_MAX_DAILY_CATALOG_BUILDS=1,
    )
    def test_public_demo_counts_catalog_regeneration(
        self,
        create_catalog_service_mock,
    ):
        self.project.status = Project.Status.READY
        self.project.save(update_fields=["status"])

        response = self.client.post(
            reverse(
                "catalog-regenerate",
                kwargs={"project_id": self.project.id},
            ),
        )

        self.assertEqual(response.status_code, 302)
        create_catalog_service_mock.return_value.build_for_project.assert_called_once_with(
            self.project
        )

        usage = DailyUsage.objects.get(user=self.user)
        self.assertEqual(usage.catalog_count, 1)

    def test_catalog_regeneration_displays_safe_configuration_error(
        self,
        create_catalog_service_mock,
    ):
        self.project.status = Project.Status.READY
        self.project.save(update_fields=["status"])

        create_catalog_service_mock.return_value.build_for_project.side_effect = (
            DataSourceConfigurationError("Unable to decrypt data source credentials.")
        )

        response = self.client.post(
            reverse(
                "catalog-regenerate",
                kwargs={"project_id": self.project.id},
            ),
            follow=True,
        )

        self.assertRedirects(
            response,
            reverse(
                "catalog-detail",
                kwargs={"project_id": self.project.id},
            ),
        )
        self.assertContains(
            response,
            "The project's data source configuration is invalid. "
            "Contact your administrator.",
            html=True,
        )
        self.assertNotContains(
            response,
            "Unable to decrypt data source credentials.",
        )

        self.project.refresh_from_db()
        self.assertEqual(self.project.status, Project.Status.READY)
