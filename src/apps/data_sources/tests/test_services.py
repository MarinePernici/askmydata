from unittest.mock import Mock, patch

from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, override_settings

from apps.catalogs.models import KnowledgeCatalog, SchemaSnapshot
from apps.data_sources.exceptions import DataSourceConnectionError
from apps.data_sources.models import DataSource
from apps.data_sources.services import DataSourceService
from apps.projects.models import Project
from apps.projects.tests.factories import create_test_project
from connectors.postgresql import PostgreSQLConnectionConfig


class SuccessfulConnector:
    def __init__(self, config):
        self.config = config

    def test_connection(self):
        return True

    def has_read_only_permissions(self):
        return True


class WritableConnector:
    def __init__(self, config):
        self.config = config

    def test_connection(self):
        return True

    def has_read_only_permissions(self):
        return False


class FailingConnector:
    def __init__(self, config):
        self.config = config

    def test_connection(self):
        return False


@override_settings(PUBLIC_DEMO_MODE=False)
class DataSourceServiceTests(TestCase):
    def setUp(self):
        self.project = create_test_project(
            name="Test project",
        )

        self.data_source = DataSource(
            project=self.project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
        )
        self.data_source.set_password("secret-password")
        self.data_source.save()

    @patch("apps.data_sources.services.logger")
    def test_successful_connection_updates_status_to_connected(self, logger):
        service = DataSourceService(
            connector_class=SuccessfulConnector,
        )

        result = service.test_connection(
            self.data_source,
        )

        self.data_source.refresh_from_db()

        self.assertTrue(result)
        self.assertEqual(
            self.data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )
        self.assertIsNotNone(
            self.data_source.last_connection_at,
        )

        logger.info.assert_called_once_with(
            "Data source connection tested.",
            extra={
                "event": "data_source.connection_tested",
                "project_id": self.project.id,
                "connection_status": DataSource.ConnectionStatus.CONNECTED,
            },
        )

    @patch("apps.data_sources.services.logger")
    def test_failed_connection_updates_status_to_failed(self, logger):
        service = DataSourceService(
            connector_class=FailingConnector,
        )

        result = service.test_connection(
            self.data_source,
        )

        self.data_source.refresh_from_db()

        self.assertFalse(result)
        self.assertEqual(
            self.data_source.connection_status,
            DataSource.ConnectionStatus.FAILED,
        )
        self.assertIsNotNone(
            self.data_source.last_connection_at,
        )

        logger.info.assert_called_once_with(
            "Data source connection tested.",
            extra={
                "event": "data_source.connection_tested",
                "project_id": self.project.id,
                "connection_status": DataSource.ConnectionStatus.FAILED,
            },
        )

    @patch("apps.data_sources.services.logger")
    def test_invalid_credentials_update_connection_status_to_failed(self, logger):
        self.data_source.encrypted_password = "invalid-ciphertext"
        self.data_source.connection_status = DataSource.ConnectionStatus.CONNECTED
        self.data_source.save()

        connector_class = Mock()
        service = DataSourceService(connector_class=connector_class)

        result = service.test_connection(self.data_source)

        self.data_source.refresh_from_db()

        self.assertFalse(result)
        self.assertEqual(
            self.data_source.connection_status,
            DataSource.ConnectionStatus.FAILED,
        )
        self.assertIsNotNone(self.data_source.last_connection_at)

        connector_class.assert_not_called()

        logger.info.assert_called_once_with(
            "Data source connection tested.",
            extra={
                "event": "data_source.connection_tested",
                "project_id": self.project.id,
                "connection_status": DataSource.ConnectionStatus.FAILED,
            },
        )

    def test_configure_data_source_marks_project_as_configuring(self):
        project = create_test_project(
            name="Test project",
        )

        service = DataSourceService()

        data_source = service.configure(
            project=project,
            host="localhost",
            port=5432,
            database="example",
            username="readonly",
            password="secret-password",
        )

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.CONFIGURING,
        )
        self.assertEqual(
            data_source.project,
            project,
        )

    def test_configure_updates_existing_data_source(self):
        service = DataSourceService()

        data_source_id = self.data_source.id

        updated_data_source = service.configure(
            project=self.project,
            host="new-host",
            port=5433,
            database="new_database",
            username="new_user",
            password="new-password",
        )

        self.assertEqual(
            updated_data_source.id,
            data_source_id,
        )
        self.assertEqual(
            updated_data_source.host,
            "new-host",
        )
        self.assertEqual(
            updated_data_source.port,
            5433,
        )
        self.assertEqual(
            updated_data_source.database,
            "new_database",
        )
        self.assertEqual(
            updated_data_source.username,
            "new_user",
        )
        self.assertEqual(
            updated_data_source.get_password(),
            "new-password",
        )

    def test_configure_resets_connection_status_to_not_tested(self):
        self.data_source.connection_status = DataSource.ConnectionStatus.CONNECTED
        self.data_source.save(update_fields=["connection_status"])

        service = DataSourceService()

        updated_data_source = service.configure(
            project=self.project,
            host="new-host",
            port=5432,
            database="new_database",
            username="new_user",
            password="new-password",
        )

        self.assertEqual(
            updated_data_source.connection_status,
            DataSource.ConnectionStatus.NOT_TESTED,
        )

    def test_configure_does_not_set_last_connection_at(self):
        service = DataSourceService()

        data_source = service.configure(
            project=self.project,
            host="new-host",
            port=5432,
            database="new_database",
            username="new_user",
            password="new-password",
        )

        self.assertIsNone(
            data_source.last_connection_at,
        )

    def test_configure_marks_existing_catalog_as_stale(self):
        self.project.status = Project.Status.READY
        self.project.save(update_fields=["status"])

        knowledge_catalog = KnowledgeCatalog.objects.create(
            project=self.project,
            status=KnowledgeCatalog.Status.READY,
            version=1,
        )

        SchemaSnapshot.objects.create(
            catalog=knowledge_catalog,
            version=1,
            schema_data={"tables": []},
        )

        service = DataSourceService()

        service.configure(
            project=self.project,
            host="new-host",
            port=5432,
            database="new_database",
            username="new_user",
            password="new-password",
        )

        knowledge_catalog.refresh_from_db()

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

    @patch("apps.data_sources.services.logger")
    def test_configure_and_test_saves_valid_configuration(self, logger):
        project = create_test_project(name="Test project")
        service = DataSourceService(
            connector_class=SuccessfulConnector,
        )

        data_source = service.configure_and_test(
            project=project,
            host="localhost",
            port=5432,
            database="sales",
            username="readonly",
            password="secret",
        )

        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )
        self.assertIsNotNone(
            data_source.last_connection_at,
        )

        logger.info.assert_called_once_with(
            "Data source connection tested.",
            extra={
                "event": "data_source.connection_tested",
                "project_id": project.id,
                "connection_status": DataSource.ConnectionStatus.CONNECTED,
            },
        )

    def test_configure_and_test_does_not_replace_existing_configuration_on_failure(
        self,
    ):
        project = create_test_project(name="Test project")

        existing = DataSource(
            project=project,
            host="old-host",
            port=5432,
            database="old-db",
            username="old-user",
            connection_status=DataSource.ConnectionStatus.CONNECTED,
        )
        existing.set_password("old-password")
        existing.save()

        service = DataSourceService(
            connector_class=FailingConnector,
        )

        with self.assertRaises(DataSourceConnectionError):
            service.configure_and_test(
                project=project,
                host="new-host",
                port=5432,
                database="new-db",
                username="new-user",
                password="new-password",
            )

        existing.refresh_from_db()

        self.assertEqual(existing.host, "old-host")
        self.assertEqual(existing.database, "old-db")
        self.assertEqual(existing.username, "old-user")
        self.assertEqual(
            existing.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )
        self.assertEqual(existing.get_password(), "old-password")

    def test_configure_and_test_does_not_create_data_source_on_failure(self):
        project = create_test_project(name="Test project")

        service = DataSourceService(
            connector_class=FailingConnector,
        )

        with self.assertRaises(DataSourceConnectionError):
            service.configure_and_test(
                project=project,
                host="localhost",
                port=5432,
                database="sales",
                username="readonly",
                password="wrong-password",
            )

        self.assertFalse(DataSource.objects.filter(project=project).exists())

    def test_configure_and_test_failure_does_not_change_project_status(self):
        project = create_test_project(
            name="Test project",
            status=Project.Status.READY,
        )

        service = DataSourceService(
            connector_class=FailingConnector,
        )

        with self.assertRaises(DataSourceConnectionError):
            service.configure_and_test(
                project=project,
                host="localhost",
                port=5432,
                database="sales",
                username="readonly",
                password="wrong-password",
            )

        project.refresh_from_db()

        self.assertEqual(
            project.status,
            Project.Status.READY,
        )

    def test_configure_and_test_rejects_writable_database_user(self):
        project = create_test_project(name="Test project")

        service = DataSourceService(
            connector_class=WritableConnector,
        )

        with self.assertRaises(DataSourceConnectionError):
            service.configure_and_test(
                project=project,
                host="localhost",
                port=5432,
                database="sales",
                username="writable",
                password="secret",
            )

        self.assertFalse(DataSource.objects.filter(project=project).exists())

    @override_settings(PUBLIC_DEMO_MODE=True)
    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_demo_configuration_rejects_missing_server_password(self, resolver):
        resolver.side_effect = ImproperlyConfigured(
            "Missing password configuration for demo dataset: pagila"
        )

        service = DataSourceService(
            connector_class=SuccessfulConnector,
        )

        original_host = self.data_source.host
        original_database = self.data_source.database
        original_password = self.data_source.encrypted_password

        with self.assertRaises(ImproperlyConfigured):
            service.configure_and_test(
                project=self.project,
                host="attacker.example.com",
                port=9999,
                database="attacker_db",
                username="attacker",
                password="attacker-secret",
                demo_dataset_key="pagila",
            )

        resolver.assert_called_once_with("pagila")

        self.data_source.refresh_from_db()

        self.assertEqual(self.data_source.host, original_host)
        self.assertEqual(self.data_source.database, original_database)
        self.assertEqual(self.data_source.encrypted_password, original_password)
        self.assertIsNone(self.data_source.demo_dataset_key)

    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_resolve_standard_connection_config(self, resolver):
        connector_class = Mock()
        service = DataSourceService(
            connector_class=connector_class,
        )

        config = service.resolve_connection_config(
            host="new-host",
            port=5433,
            database="new_database",
            username="new_user",
            password="new-password",
            demo_dataset_key="pagila",
        )

        self.assertIsInstance(
            config,
            PostgreSQLConnectionConfig,
        )
        self.assertEqual(config.host, "new-host")
        self.assertEqual(config.port, 5433)
        self.assertEqual(config.database, "new_database")
        self.assertEqual(config.user, "new_user")
        self.assertEqual(config.password, "new-password")

        resolver.assert_not_called()
        connector_class.assert_not_called()

        self.data_source.refresh_from_db()

        self.assertEqual(self.data_source.host, "localhost")
        self.assertEqual(self.data_source.database, "example")
        self.assertEqual(
            self.data_source.get_password(),
            "secret-password",
        )

    def test_validate_connection_accepts_read_only_source(self):
        connector_class = Mock()
        connector = connector_class.return_value

        connector.test_connection.return_value = True
        connector.has_read_only_permissions.return_value = True

        service = DataSourceService(
            connector_class=connector_class,
        )
        config = self.data_source.to_connection_config()

        result = service.validate_connection(config)

        self.assertIsNone(result)

        connector_class.assert_called_once_with(config)
        connector.test_connection.assert_called_once_with()
        connector.has_read_only_permissions.assert_called_once_with()

    def test_validate_connection_rejects_failed_connection(self):
        connector_class = Mock()
        connector = connector_class.return_value

        connector.test_connection.return_value = False

        service = DataSourceService(
            connector_class=connector_class,
        )
        config = self.data_source.to_connection_config()

        with self.assertRaisesMessage(
            DataSourceConnectionError,
            "Unable to connect to the data source.",
        ):
            service.validate_connection(config)

        connector_class.assert_called_once_with(config)
        connector.test_connection.assert_called_once_with()
        connector.has_read_only_permissions.assert_not_called()

    def test_validate_connection_rejects_writable_source(self):
        connector_class = Mock()
        connector = connector_class.return_value

        connector.test_connection.return_value = True
        connector.has_read_only_permissions.return_value = False

        service = DataSourceService(
            connector_class=connector_class,
        )
        config = self.data_source.to_connection_config()

        with self.assertRaisesMessage(
            DataSourceConnectionError,
            "The database user must have read-only permissions.",
        ):
            service.validate_connection(config)

        connector_class.assert_called_once_with(config)
        connector.test_connection.assert_called_once_with()
        connector.has_read_only_permissions.assert_called_once_with()

    @patch("apps.data_sources.services.logger")
    def test_persist_validated_connection_saves_configuration(
        self,
        logger,
    ):
        project = create_test_project(
            name="New project",
        )
        connector_class = Mock()

        service = DataSourceService(
            connector_class=connector_class,
        )
        config = service.resolve_connection_config(
            host="new-host",
            port=5433,
            database="new_database",
            username="new_user",
            password="new-password",
        )

        data_source = service.persist_validated_connection(
            project=project,
            config=config,
        )

        data_source.refresh_from_db()
        project.refresh_from_db()

        self.assertEqual(data_source.project, project)
        self.assertEqual(data_source.host, config.host)
        self.assertEqual(data_source.port, config.port)
        self.assertEqual(data_source.database, config.database)
        self.assertEqual(data_source.username, config.user)
        self.assertEqual(
            data_source.get_password(),
            config.password,
        )
        self.assertNotEqual(
            data_source.encrypted_password,
            config.password,
        )
        self.assertIsNone(data_source.demo_dataset_key)
        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )
        self.assertIsNotNone(data_source.last_connection_at)
        self.assertEqual(
            project.status,
            Project.Status.CONFIGURING,
        )

        connector_class.assert_not_called()

        logger.info.assert_called_once_with(
            "Data source connection tested.",
            extra={
                "event": "data_source.connection_tested",
                "project_id": project.id,
                "connection_status": (DataSource.ConnectionStatus.CONNECTED),
            },
        )

    def test_persist_validated_connection_updates_existing_source(self):
        self.data_source.demo_dataset_key = "pagila"
        self.data_source.save(
            update_fields=["demo_dataset_key"],
        )

        original_id = self.data_source.id
        original_password = self.data_source.encrypted_password

        connector_class = Mock()
        service = DataSourceService(
            connector_class=connector_class,
        )

        config = service.resolve_connection_config(
            host="updated-host",
            port=5433,
            database="updated_database",
            username="updated_user",
            password="updated-password",
        )

        data_source = service.persist_validated_connection(
            project=self.project,
            config=config,
            demo_dataset_key="pagila",
        )

        data_source.refresh_from_db()

        self.assertEqual(data_source.id, original_id)
        self.assertEqual(data_source.host, config.host)
        self.assertEqual(data_source.port, config.port)
        self.assertEqual(data_source.database, config.database)
        self.assertEqual(data_source.username, config.user)
        self.assertEqual(
            data_source.get_password(),
            config.password,
        )
        self.assertNotEqual(
            data_source.encrypted_password,
            original_password,
        )
        self.assertIsNone(data_source.demo_dataset_key)
        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )
        self.assertIsNotNone(data_source.last_connection_at)
        self.assertEqual(
            DataSource.objects.filter(
                project=self.project,
            ).count(),
            1,
        )

        connector_class.assert_not_called()

    def test_has_source_changed_returns_false_for_identical_config(self):
        service = DataSourceService()
        config = self.data_source.to_connection_config()

        self.assertFalse(
            service.has_source_changed(
                data_source=self.data_source,
                config=config,
            )
        )

    def test_has_source_changed_detects_each_identity_field(self):
        service = DataSourceService()

        parameters = {
            "host": self.data_source.host,
            "port": self.data_source.port,
            "database": self.data_source.database,
            "username": self.data_source.username,
            "password": self.data_source.get_password(),
        }

        changes = {
            "host": "different-host",
            "port": 5433,
            "database": "different_database",
            "username": "different_user",
        }

        for field, value in changes.items():
            with self.subTest(field=field):
                config = service.resolve_connection_config(
                    **{
                        **parameters,
                        field: value,
                    }
                )

                self.assertTrue(
                    service.has_source_changed(
                        data_source=self.data_source,
                        config=config,
                    )
                )

    def test_has_source_changed_ignores_password_and_demo_key(self):
        service = DataSourceService()

        config = service.resolve_connection_config(
            host=self.data_source.host,
            port=self.data_source.port,
            database=self.data_source.database,
            username=self.data_source.username,
            password="different-password",
        )

        self.assertFalse(
            service.has_source_changed(
                data_source=self.data_source,
                config=config,
                demo_dataset_key="pagila",
            )
        )


@override_settings(PUBLIC_DEMO_MODE=True)
class DemoDataSourceServiceTests(TestCase):
    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_demo_configuration_ignores_arbitrary_connection_parameters(
        self,
        resolver,
    ):
        resolver.return_value = {
            "host": "trusted-demo-host",
            "port": 5432,
            "database": "pagila",
            "username": "pagila_readonly",
            "password": "server-secret",
        }

        project = create_test_project(name="Demo project")
        service = DataSourceService(connector_class=SuccessfulConnector)

        data_source = service.configure_and_test(
            project=project,
            host="attacker-host",
            port=9999,
            database="attacker-db",
            username="attacker",
            password="attacker-password",
            demo_dataset_key="pagila",
        )

        data_source.refresh_from_db()

        self.assertEqual(data_source.demo_dataset_key, "pagila")
        self.assertEqual(data_source.host, "trusted-demo-host")
        self.assertEqual(data_source.port, 5432)
        self.assertEqual(data_source.database, "pagila")
        self.assertEqual(data_source.username, "pagila_readonly")
        self.assertEqual(data_source.get_password(), "server-secret")
        self.assertEqual(
            data_source.connection_status, DataSource.ConnectionStatus.CONNECTED
        )

    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_demo_configuration_rejects_missing_dataset(self, resolver):
        project = create_test_project(name="Demo project")
        service = DataSourceService(connector_class=SuccessfulConnector)

        with self.assertRaises(DataSourceConnectionError):
            service.configure_and_test(
                project=project,
                host="attacker-host",
                port=5432,
                database="attacker-db",
                username="attacker",
                password="attacker-password",
            )

        resolver.assert_not_called()
        self.assertFalse(DataSource.objects.filter(project=project).exists())

    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_demo_configuration_rejects_unknown_dataset(self, resolver):
        resolver.side_effect = ValueError("Unknown demo dataset.")
        project = create_test_project(name="Demo project")
        service = DataSourceService(connector_class=SuccessfulConnector)

        with self.assertRaises(DataSourceConnectionError):
            service.configure_and_test(
                project=project,
                host="attacker-host",
                port=5432,
                database="attacker-db",
                username="attacker",
                password="attacker-password",
                demo_dataset_key="unknown",
            )

        self.assertFalse(DataSource.objects.filter(project=project).exists())

    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_resolve_demo_connection_uses_server_parameters(self, resolver):
        resolver.return_value = {
            "host": "trusted-demo-host",
            "port": 5432,
            "database": "pagila",
            "username": "pagila_readonly",
            "password": "server-secret",
        }

        connector_class = Mock()
        service = DataSourceService(
            connector_class=connector_class,
        )

        config = service.resolve_connection_config(
            host="attacker-host",
            port=9999,
            database="attacker-db",
            username="attacker",
            password="attacker-password",
            demo_dataset_key="pagila",
        )

        self.assertIsInstance(
            config,
            PostgreSQLConnectionConfig,
        )
        self.assertEqual(config.host, "trusted-demo-host")
        self.assertEqual(config.port, 5432)
        self.assertEqual(config.database, "pagila")
        self.assertEqual(config.user, "pagila_readonly")
        self.assertEqual(config.password, "server-secret")

        resolver.assert_called_once_with("pagila")
        connector_class.assert_not_called()

    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_resolve_demo_connection_requires_dataset(self, resolver):
        service = DataSourceService()

        for dataset_key in (None, ""):
            with (
                self.subTest(dataset_key=dataset_key),
                self.assertRaisesMessage(
                    DataSourceConnectionError,
                    "A demo dataset must be selected.",
                ),
            ):
                service.resolve_connection_config(
                    demo_dataset_key=dataset_key,
                )

        resolver.assert_not_called()

    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_resolve_demo_connection_rejects_unknown_dataset(self, resolver):
        resolver.side_effect = ValueError(
            "Unknown demo dataset.",
        )

        service = DataSourceService()

        with self.assertRaisesMessage(
            DataSourceConnectionError,
            "Invalid demo dataset.",
        ):
            service.resolve_connection_config(
                demo_dataset_key="unknown",
            )

        resolver.assert_called_once_with("unknown")

    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_resolve_demo_connection_propagates_configuration_error(
        self,
        resolver,
    ):
        resolver.side_effect = ImproperlyConfigured(
            "Missing password configuration for demo dataset: pagila"
        )

        service = DataSourceService()

        with self.assertRaises(ImproperlyConfigured):
            service.resolve_connection_config(
                demo_dataset_key="pagila",
            )

        resolver.assert_called_once_with("pagila")

    @patch("apps.data_sources.services.get_demo_dataset_connection")
    def test_persist_validated_demo_connection_preserves_dataset_key(
        self,
        resolver,
    ):
        resolver.return_value = {
            "host": "trusted-demo-host",
            "port": 5432,
            "database": "pagila",
            "username": "pagila_readonly",
            "password": "server-secret",
        }

        project = create_test_project(
            name="Demo project",
        )
        connector_class = Mock()

        service = DataSourceService(
            connector_class=connector_class,
        )

        config = service.resolve_connection_config(
            demo_dataset_key="pagila",
        )

        data_source = service.persist_validated_connection(
            project=project,
            config=config,
            demo_dataset_key="pagila",
        )

        data_source.refresh_from_db()
        project.refresh_from_db()

        self.assertEqual(data_source.demo_dataset_key, "pagila")
        self.assertEqual(data_source.host, config.host)
        self.assertEqual(data_source.port, config.port)
        self.assertEqual(data_source.database, config.database)
        self.assertEqual(data_source.username, config.user)
        self.assertEqual(
            data_source.get_password(),
            config.password,
        )
        self.assertNotEqual(
            data_source.encrypted_password,
            config.password,
        )
        self.assertEqual(
            data_source.connection_status,
            DataSource.ConnectionStatus.CONNECTED,
        )
        self.assertIsNotNone(data_source.last_connection_at)
        self.assertEqual(
            project.status,
            Project.Status.CONFIGURING,
        )

        resolver.assert_called_once_with("pagila")
        connector_class.assert_not_called()

    def test_has_source_changed_ignores_connection_parameters_for_same_dataset(
        self,
    ):
        project = create_test_project(
            name="Demo project",
        )

        data_source = DataSource.objects.create(
            project=project,
            demo_dataset_key="pagila",
            host="original-host",
            port=5432,
            database="original_database",
            username="original_user",
        )

        config = PostgreSQLConnectionConfig(
            host="different-host",
            port=5433,
            database="different_database",
            user="different_user",
            password="different-password",
        )

        service = DataSourceService()

        self.assertFalse(
            service.has_source_changed(
                data_source=data_source,
                config=config,
                demo_dataset_key="pagila",
            )
        )

    def test_has_source_changed_detects_different_demo_dataset(self):
        project = create_test_project(
            name="Demo project",
        )

        data_source = DataSource.objects.create(
            project=project,
            demo_dataset_key="pagila",
            host="demo-host",
            port=5432,
            database="demo_database",
            username="readonly",
        )

        config = PostgreSQLConnectionConfig(
            host=data_source.host,
            port=data_source.port,
            database=data_source.database,
            user=data_source.username,
            password="server-secret",
        )

        service = DataSourceService()

        self.assertTrue(
            service.has_source_changed(
                data_source=data_source,
                config=config,
                demo_dataset_key="eeg",
            )
        )
