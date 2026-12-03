from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.catalogs.models import CatalogScope
from apps.data_sources.models import DataSource
from apps.data_sources.services import DataSourceService
from apps.projects.models import Project
from config.demo_datasets import DEMO_DATASETS
from connectors.postgresql import PostgreSQLConnector


class ProjectListViewTests(TestCase):
    def test_user_only_sees_own_projects(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        other_user = get_user_model().objects.create_user(
            username="other-user",
            password="test-password",
        )

        own_project = Project.objects.create(
            owner=user,
            name="My project",
        )
        other_project = Project.objects.create(
            owner=other_user,
            name="Other project",
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse("project-list"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, own_project.name)
        self.assertNotContains(response, other_project.name)
        self.assertContains(
            response,
            reverse(
                "project-detail",
                kwargs={"project_id": own_project.id},
            ),
        )

    def test_project_list_displays_create_project_action(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse("project-list"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Create project")
        self.assertContains(
            response,
            reverse("project-create"),
        )

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(
            reverse("project-list"),
        )

        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('project-list')}",
        )

    def test_anonymous_user_cannot_create_project(self):
        response = self.client.post(
            reverse("project-create"),
            {
                "name": "New project",
                "description": "Test description",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('project-create')}",
        )
        self.assertFalse(Project.objects.filter(name="New project").exists())

    def test_user_cannot_access_another_users_project(self):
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
                "project-detail",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

    def test_project_detail_redirects_owner_to_data_overview(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )

        project = Project.objects.create(
            owner=user,
            name="My project",
            description="My description",
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "project-detail",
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

    def test_user_can_update_own_project(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Old name",
            description="Old description",
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-update",
                kwargs={"project_id": project.id},
            ),
            {
                "name": "New name",
                "description": "New description",
            },
        )

        self.assertEqual(response.status_code, 302)

        project.refresh_from_db()

        self.assertEqual(project.name, "New name")
        self.assertEqual(project.description, "New description")

    def test_user_cannot_update_another_users_project(self):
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
            description="Original description",
        )

        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-update",
                kwargs={"project_id": project.id},
            ),
            {
                "name": "Hacked name",
                "description": "Hacked description",
            },
        )

        self.assertEqual(response.status_code, 404)

        project.refresh_from_db()

        self.assertEqual(project.name, "Other project")
        self.assertEqual(project.description, "Original description")

    def test_user_can_archive_own_project(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Project to archive",
            status=Project.Status.READY,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-archive",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 302)

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.ARCHIVED,
        )

    def test_user_cannot_archive_another_users_project(self):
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
                "project-archive",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

        project.refresh_from_db()

        self.assertNotEqual(
            project.status,
            Project.Status.ARCHIVED,
        )

    def test_user_cannot_create_project_without_name(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse("project-create"),
            {
                "name": "",
                "description": "Test description",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Project.objects.exists())

    def test_user_cannot_update_project_without_name(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Original name",
            description="Original description",
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-update",
                kwargs={"project_id": project.id},
            ),
            {
                "name": "",
                "description": "Updated description",
            },
        )

        self.assertEqual(response.status_code, 200)

        project.refresh_from_db()

        self.assertEqual(project.name, "Original name")
        self.assertEqual(project.description, "Original description")

    def test_create_project_without_name_displays_form_error(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse("project-create"),
            {
                "name": "",
                "description": "Test description",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required.")

    def test_update_project_without_name_displays_form_error(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Original name",
            description="Original description",
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-update",
                kwargs={"project_id": project.id},
            ),
            {
                "name": "",
                "description": "Updated description",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required.")

    def test_user_cannot_create_project_with_blank_name(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse("project-create"),
            {
                "name": "   ",
                "description": "Test description",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Project.objects.exists())
        self.assertContains(response, "This field is required.")

    def test_user_cannot_archive_incomplete_project(self):
        user = get_user_model().objects.create_user(
            username="archive-incomplete-user",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Incomplete project",
            status=Project.Status.CONFIGURING,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-archive",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.CONFIGURING,
        )

    def test_user_can_restore_own_archived_project(self):
        user = get_user_model().objects.create_user(
            username="restore-user",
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
                "project-restore",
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

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.READY,
        )

    def test_user_cannot_restore_active_project(self):
        user = get_user_model().objects.create_user(
            username="restore-active-user",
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
                "project-restore",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.READY,
        )

    def test_user_can_delete_own_incomplete_project(self):
        user = get_user_model().objects.create_user(
            username="delete-incomplete-user",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Incomplete project",
            status=Project.Status.CONFIGURING,
        )
        project_id = project.id
        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-delete",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertRedirects(
            response,
            reverse("project-list"),
        )

        self.assertFalse(Project.objects.filter(id=project_id).exists())

    def test_user_cannot_delete_ready_project(self):
        user = get_user_model().objects.create_user(
            username="delete-ready-user",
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
                "project-delete",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Project.objects.filter(id=project.id).exists())

    def test_user_cannot_restore_another_users_project(self):
        user = get_user_model().objects.create_user(
            username="restore-user",
            password="test-password",
        )
        other_user = get_user_model().objects.create_user(
            username="restore-other-user",
            password="test-password",
        )
        project = Project.objects.create(
            owner=other_user,
            name="Other archived project",
            status=Project.Status.ARCHIVED,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-restore",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

        project.refresh_from_db()
        self.assertEqual(
            project.status,
            Project.Status.ARCHIVED,
        )

    def test_user_cannot_delete_another_users_project(self):
        user = get_user_model().objects.create_user(
            username="delete-user",
            password="test-password",
        )
        other_user = get_user_model().objects.create_user(
            username="delete-other-user",
            password="test-password",
        )
        project = Project.objects.create(
            owner=other_user,
            name="Other incomplete project",
            status=Project.Status.CONFIGURING,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-delete",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 404)

        self.assertTrue(Project.objects.filter(id=project.id).exists())

    def test_project_list_groups_projects_by_lifecycle_status(self):
        user = get_user_model().objects.create_user(
            username="project-list-user",
            password="test-password",
        )
        other_user = get_user_model().objects.create_user(
            username="other-project-list-user",
            password="test-password",
        )

        ready_project = Project.objects.create(
            owner=user,
            name="Ready project",
            status=Project.Status.READY,
        )
        regenerating_project = Project.objects.create(
            owner=user,
            name="Regenerating project",
            status=Project.Status.REGENERATING_CATALOG,
        )
        draft_project = Project.objects.create(
            owner=user,
            name="Draft project",
            status=Project.Status.DRAFT,
        )
        configuring_project = Project.objects.create(
            owner=user,
            name="Configuring project",
            status=Project.Status.CONFIGURING,
        )
        building_project = Project.objects.create(
            owner=user,
            name="Building project",
            status=Project.Status.BUILDING_CATALOG,
        )
        archived_project = Project.objects.create(
            owner=user,
            name="Archived project",
            status=Project.Status.ARCHIVED,
        )

        Project.objects.create(
            owner=other_user,
            name="Other user's project",
            status=Project.Status.READY,
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse("project-list"),
        )

        self.assertEqual(response.status_code, 200)

        self.assertQuerySetEqual(
            response.context["active_projects"],
            [regenerating_project, ready_project],
        )

        self.assertQuerySetEqual(
            response.context["setup_projects"],
            [building_project, configuring_project, draft_project],
        )
        self.assertQuerySetEqual(
            response.context["archived_projects"],
            [archived_project],
            ordered=False,
        )

    def test_project_list_provides_setup_destination_for_incomplete_projects(self):
        user = get_user_model().objects.create_user(
            username="setup-destination-user",
            password="test-password",
        )

        draft_project = Project.objects.create(
            owner=user,
            name="Draft project",
            status=Project.Status.DRAFT,
        )

        configuring_project = Project.objects.create(
            owner=user,
            name="Configuring project",
            status=Project.Status.CONFIGURING,
        )
        DataSource.objects.create(
            project=configuring_project,
        )

        confirmation_project = Project.objects.create(
            owner=user,
            name="Confirmation project",
            status=Project.Status.CONFIGURING,
        )
        DataSource.objects.create(
            project=confirmation_project,
        )
        CatalogScope.objects.create(
            project=confirmation_project,
        )

        self.client.force_login(user)

        response = self.client.get(
            reverse("project-list"),
        )

        setup_items = {
            item["project"].id: item["setup_url_name"]
            for item in response.context["setup_project_items"]
        }

        self.assertEqual(
            setup_items[draft_project.id],
            "data-source-configure",
        )
        self.assertEqual(
            setup_items[configuring_project.id],
            "catalog-scope",
        )
        self.assertEqual(
            setup_items[confirmation_project.id],
            "catalog-confirmation",
        )

    def test_user_cannot_update_archived_project(self):
        user = get_user_model().objects.create_user(
            username="archived-update-user",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Archived project",
            description="Original description",
            status=Project.Status.ARCHIVED,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse(
                "project-update",
                kwargs={"project_id": project.id},
            ),
            {
                "name": "Modified project",
                "description": "Modified description",
            },
        )

        self.assertRedirects(
            response,
            reverse(
                "project-update",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

        project.refresh_from_db()

        self.assertEqual(project.name, "Archived project")
        self.assertEqual(project.description, "Original description")

    def test_archived_project_settings_are_read_only(self):
        user = get_user_model().objects.create_user(
            username="archived-settings-user",
            password="test-password",
        )
        project = Project.objects.create(
            owner=user,
            name="Archived project",
            status=Project.Status.ARCHIVED,
        )
        self.client.force_login(user)

        response = self.client.get(
            reverse(
                "project-update",
                kwargs={"project_id": project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Restore project")
        self.assertContains(response, "disabled")
        self.assertNotContains(response, "Save changes")
        self.assertNotContains(response, "Archive project")


@override_settings(PUBLIC_DEMO_MODE=False)
class ProjectCreationViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="project-creation-user",
            password="test-password",
        )
        self.client.force_login(self.user)

        self.url = reverse("project-create")

        self.payload = {
            "name": "New project",
            "description": "Test description",
            "host": "localhost",
            "port": 5432,
            "database": "test_database",
            "username": "readonly_user",
            "password": "source-password",
        }

    def test_creation_displays_combined_setup_form(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "projects/project_setup.html",
        )

        self.assertIn(
            "name",
            response.context["project_form"].fields,
        )
        self.assertIn(
            "host",
            response.context["data_source_form"].fields,
        )
        self.assertNotContains(
            response,
            'name="business_context"',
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
    def test_authenticated_user_can_create_project_and_source(
        self,
        mock_connection,
        mock_permissions,
    ):
        response = self.client.post(
            self.url,
            self.payload,
        )

        project = Project.objects.get(
            owner=self.user,
            name="New project",
        )
        data_source = DataSource.objects.get(
            project=project,
        )

        self.assertRedirects(
            response,
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

        self.assertEqual(
            project.description,
            "Test description",
        )
        self.assertEqual(
            project.status,
            Project.Status.CONFIGURING,
        )
        self.assertEqual(
            project.business_context,
            "",
        )
        self.assertEqual(
            data_source.host,
            self.payload["host"],
        )
        self.assertEqual(
            data_source.port,
            self.payload["port"],
        )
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
        self.assertNotEqual(
            data_source.encrypted_password,
            self.payload["password"],
        )
        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )
        self.assertIsNotNone(
            data_source.last_connection_at,
        )
        self.assertFalse(
            CatalogScope.objects.filter(
                project=project,
            ).exists()
        )

        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()

    @patch.object(PostgreSQLConnector, "test_connection")
    def test_invalid_project_form_does_not_test_connection(
        self,
        mock_connection,
    ):
        response = self.client.post(
            self.url,
            {
                **self.payload,
                "name": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "name",
            response.context["project_form"].errors,
        )
        self.assertFalse(Project.objects.exists())
        self.assertFalse(DataSource.objects.exists())

        mock_connection.assert_not_called()

    @patch.object(PostgreSQLConnector, "test_connection")
    def test_invalid_source_form_does_not_create_project(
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
        self.assertFalse(Project.objects.exists())
        self.assertFalse(DataSource.objects.exists())

        mock_connection.assert_not_called()

    @patch.object(
        PostgreSQLConnector,
        "has_read_only_permissions",
    )
    @patch.object(
        PostgreSQLConnector,
        "test_connection",
        return_value=False,
    )
    def test_connection_failure_does_not_create_project(
        self,
        mock_connection,
        mock_permissions,
    ):
        response = self.client.post(
            self.url,
            self.payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["data_source_form"].non_field_errors())
        self.assertFalse(Project.objects.exists())
        self.assertFalse(DataSource.objects.exists())

        mock_connection.assert_called_once()
        mock_permissions.assert_not_called()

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
    def test_non_read_only_source_does_not_create_project(
        self,
        mock_connection,
        mock_permissions,
    ):
        response = self.client.post(
            self.url,
            self.payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["data_source_form"].non_field_errors())
        self.assertFalse(Project.objects.exists())
        self.assertFalse(DataSource.objects.exists())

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
    def test_creation_rolls_back_if_source_persistence_fails(
        self,
        mock_connection,
        mock_permissions,
    ):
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
                self.payload,
            )

        self.assertFalse(Project.objects.exists())
        self.assertFalse(DataSource.objects.exists())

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
    def test_creation_ignores_submitted_business_context(
        self,
        mock_connection,
        mock_permissions,
    ):
        response = self.client.post(
            self.url,
            {
                **self.payload,
                "business_context": "Unexpected context.",
            },
        )

        self.assertEqual(response.status_code, 302)

        project = Project.objects.get(
            owner=self.user,
            name="New project",
        )

        self.assertEqual(project.business_context, "")

    @override_settings(
        PUBLIC_DEMO_MODE=True,
        DEMO_MAX_PROJECTS_PER_USER=1,
    )
    @patch.object(PostgreSQLConnector, "test_connection")
    def test_public_demo_enforces_project_limit(
        self,
        mock_connection,
    ):
        Project.objects.create(
            owner=self.user,
            name="Existing project",
        )

        response = self.client.post(
            self.url,
            {
                "name": "Second project",
                "dataset": "pagila",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["project_form"].non_field_errors())
        self.assertEqual(
            Project.objects.filter(
                owner=self.user,
            ).count(),
            1,
        )
        self.assertFalse(DataSource.objects.exists())

        mock_connection.assert_not_called()

    @override_settings(
        PUBLIC_DEMO_MODE=True,
        DEMO_MAX_PROJECTS_PER_USER=5,
    )
    @patch(
        "apps.data_sources.services.get_demo_dataset_connection",
        return_value={
            "host": "demo-db",
            "port": 5432,
            "database": "pagila",
            "username": "pagila_readonly",
            "password": "server-password",
        },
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
    def test_public_demo_creates_project_with_server_configuration(
        self,
        mock_connection,
        mock_permissions,
        mock_demo_connection,
    ):
        response = self.client.post(
            self.url,
            {
                "name": "Demo project",
                "dataset": "pagila",
                "host": "unauthorized-host",
                "port": 9999,
                "database": "unauthorized-database",
                "username": "unauthorized-user",
                "password": "unauthorized-password",
                "business_context": "Unauthorized context.",
            },
        )

        project = Project.objects.get(
            owner=self.user,
            name="Demo project",
        )
        data_source = DataSource.objects.get(
            project=project,
        )

        self.assertRedirects(
            response,
            reverse(
                "catalog-scope",
                kwargs={"project_id": project.id},
            ),
            fetch_redirect_response=False,
        )

        self.assertEqual(project.business_context, "")
        self.assertEqual(
            data_source.demo_dataset_key,
            "pagila",
        )
        self.assertEqual(data_source.host, "demo-db")
        self.assertEqual(data_source.port, 5432)
        self.assertEqual(data_source.database, "pagila")
        self.assertEqual(
            data_source.username,
            "pagila_readonly",
        )
        self.assertEqual(
            data_source.get_password(),
            "server-password",
        )
        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )

        mock_demo_connection.assert_called_once_with(
            "pagila",
        )
        mock_connection.assert_called_once()
        mock_permissions.assert_called_once()


@override_settings(PUBLIC_DEMO_MODE=False)
class ProjectBusinessContextViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="business-context-user",
            password="test-password",
        )
        self.client.force_login(self.user)

        self.project = Project.objects.create(
            owner=self.user,
            name="Test project",
            description="Original description.",
            business_context="Original context.",
            status=Project.Status.CONFIGURING,
        )

    def test_update_business_context_from_project_settings(self):
        self.project.status = Project.Status.READY
        self.project.save(update_fields=["status"])

        response = self.client.post(
            reverse(
                "project-update",
                kwargs={"project_id": self.project.id},
            ),
            {
                "name": self.project.name,
                "description": self.project.description,
                "business_context": "Updated business context.",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.project.refresh_from_db()

        self.assertEqual(
            self.project.business_context,
            "Updated business context.",
        )
        self.assertEqual(
            self.project.status,
            Project.Status.READY,
        )

    def test_update_project_can_clear_business_context(self):
        response = self.client.post(
            reverse(
                "project-update",
                kwargs={"project_id": self.project.id},
            ),
            {
                "name": self.project.name,
                "description": self.project.description,
                "business_context": "",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.project.refresh_from_db()

        self.assertEqual(self.project.business_context, "")

    def test_update_project_rejects_excessive_business_context(self):
        for url_name in ("project-update",):
            with self.subTest(url_name=url_name):
                response = self.client.post(
                    reverse(
                        url_name,
                        kwargs={"project_id": self.project.id},
                    ),
                    {
                        "name": "Modified project",
                        "description": "Modified description.",
                        "business_context": "a" * 2001,
                    },
                )

                self.assertEqual(response.status_code, 200)
                self.assertIn(
                    "business_context",
                    response.context["form"].errors,
                )

                self.project.refresh_from_db()

                self.assertEqual(
                    self.project.name,
                    "Test project",
                )
                self.assertEqual(
                    self.project.business_context,
                    "Original context.",
                )

    def test_project_forms_initialize_business_context(self):
        for url_name in ("project-update",):
            with self.subTest(url_name=url_name):
                response = self.client.get(
                    reverse(
                        url_name,
                        kwargs={"project_id": self.project.id},
                    ),
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.context["form"]["business_context"].value(),
                    "Original context.",
                )
                self.assertContains(
                    response,
                    'name="business_context"',
                )
                self.assertContains(
                    response,
                    'maxlength="2000"',
                )
                self.assertContains(
                    response,
                    "Original context.",
                )

    @override_settings(PUBLIC_DEMO_MODE=True)
    def test_public_demo_update_ignores_submitted_business_context(self):
        for url_name in ("project-update",):
            with self.subTest(url_name=url_name):
                response = self.client.post(
                    reverse(
                        url_name,
                        kwargs={"project_id": self.project.id},
                    ),
                    {
                        "name": self.project.name,
                        "description": self.project.description,
                        "business_context": "Unauthorized context.",
                    },
                )

                self.assertEqual(response.status_code, 302)

                self.project.refresh_from_db()

                self.assertEqual(
                    self.project.business_context,
                    "Original context.",
                )

    @override_settings(PUBLIC_DEMO_MODE=True)
    def test_public_demo_creation_omits_business_context(self):
        response = self.client.get(
            reverse("project-create"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(
            "business_context",
            response.context["project_form"].fields,
        )
        self.assertNotContains(
            response,
            'name="business_context"',
        )
        self.assertNotContains(
            response,
            'id="id_demo_business_context"',
        )

    @override_settings(PUBLIC_DEMO_MODE=True)
    def test_public_demo_settings_display_predefined_business_context(
        self,
    ):
        DataSource.objects.create(
            project=self.project,
            demo_dataset_key="pagila",
        )

        response = self.client.get(
            reverse(
                "project-update",
                kwargs={"project_id": self.project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)

        expected_context = DEMO_DATASETS["pagila"].business_context

        self.assertEqual(
            response.context["business_context"],
            expected_context,
        )
        self.assertNotIn(
            "business_context",
            response.context["form"].fields,
        )
        self.assertNotContains(
            response,
            'name="business_context"',
        )
        self.assertContains(
            response,
            expected_context,
        )

        html = response.content.decode()

        textarea = html.split(
            'id="id_demo_business_context"',
            1,
        )[1].split(">", 1)[0]

        self.assertIn("readonly", textarea)

    @override_settings(PUBLIC_DEMO_MODE=True)
    def test_public_demo_settings_without_data_source_are_available(
        self,
    ):
        response = self.client.get(
            reverse(
                "project-update",
                kwargs={"project_id": self.project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["business_context"],
            "",
        )
        self.assertNotContains(
            response,
            'name="business_context"',
        )

    def test_archived_project_business_context_cannot_be_updated(self):
        self.project.status = Project.Status.ARCHIVED
        self.project.save(update_fields=["status"])

        response = self.client.post(
            reverse(
                "project-update",
                kwargs={"project_id": self.project.id},
            ),
            {
                "name": self.project.name,
                "description": self.project.description,
                "business_context": "Unauthorized context.",
            },
        )

        self.assertRedirects(
            response,
            reverse(
                "project-update",
                kwargs={"project_id": self.project.id},
            ),
            fetch_redirect_response=False,
        )

        self.project.refresh_from_db()

        self.assertEqual(
            self.project.business_context,
            "Original context.",
        )

    def test_other_user_cannot_update_business_context(self):
        other_user = get_user_model().objects.create_user(
            username="other-context-user",
            password="test-password",
        )

        self.client.force_login(other_user)

        for url_name in ("project-update",):
            with self.subTest(url_name=url_name):
                response = self.client.post(
                    reverse(
                        url_name,
                        kwargs={"project_id": self.project.id},
                    ),
                    {
                        "name": self.project.name,
                        "description": self.project.description,
                        "business_context": "Unauthorized context.",
                    },
                )

                self.assertEqual(response.status_code, 404)

                self.project.refresh_from_db()

                self.assertEqual(
                    self.project.business_context,
                    "Original context.",
                )

    def test_project_settings_displays_regeneration_notice(self):
        self.project.status = Project.Status.READY
        self.project.save(update_fields=["status"])

        response = self.client.get(
            reverse(
                "project-update",
                kwargs={"project_id": self.project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Changes to the business context will take effect "
            "after the knowledge catalog is regenerated.",
        )

    def test_archived_project_displays_disabled_business_context(self):
        self.project.status = Project.Status.ARCHIVED
        self.project.save(update_fields=["status"])

        response = self.client.get(
            reverse(
                "project-update",
                kwargs={"project_id": self.project.id},
            ),
        )

        self.assertEqual(response.status_code, 200)

        html = response.content.decode()
        textarea = html.split(
            'name="business_context"',
            1,
        )[1].split(">", 1)[0]

        self.assertIn("disabled", textarea)
        self.assertContains(response, "Original context.")
