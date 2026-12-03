import logging

from django.conf import settings
from django.utils import timezone

from apps.catalogs.services import CatalogService
from apps.data_sources.exceptions import (
    DataSourceConfigurationError,
    DataSourceConnectionError,
)
from apps.data_sources.models import DataSource
from apps.projects.models import Project
from apps.projects.services import ProjectService
from config.demo_datasets import get_demo_dataset_connection
from connectors.postgresql import (
    PostgreSQLConnectionConfig,
    PostgreSQLConnector,
)

logger = logging.getLogger(__name__)


class DataSourceService:
    def __init__(
        self,
        connector_class=PostgreSQLConnector,
        project_service: ProjectService | None = None,
        catalog_service: CatalogService | None = None,
    ) -> None:
        self._connector_class = connector_class
        self._project_service = project_service or ProjectService()
        self._catalog_service = catalog_service or CatalogService()

    def test_connection(
        self,
        data_source: DataSource,
    ) -> bool:
        try:
            config = data_source.to_connection_config()
        except DataSourceConfigurationError:
            is_connected = False
        else:
            connector = self._connector_class(config)
            is_connected = connector.test_connection()

        data_source.connection_status = (
            DataSource.ConnectionStatus.CONNECTED
            if is_connected
            else DataSource.ConnectionStatus.FAILED
        )
        data_source.last_connection_at = timezone.now()

        data_source.save(
            update_fields=[
                "connection_status",
                "last_connection_at",
                "updated_at",
            ]
        )

        logger.info(
            "Data source connection tested.",
            extra={
                "event": "data_source.connection_tested",
                "project_id": data_source.project_id,
                "connection_status": data_source.connection_status,
            },
        )

        return is_connected

    def resolve_connection_config(
        self,
        host: str = "",
        port: int = 5432,
        database: str = "",
        username: str = "",
        password: str = "",
        demo_dataset_key: str | None = None,
    ) -> PostgreSQLConnectionConfig:
        if settings.PUBLIC_DEMO_MODE:
            if not demo_dataset_key:
                raise DataSourceConnectionError("A demo dataset must be selected.")

            try:
                connection = get_demo_dataset_connection(
                    demo_dataset_key,
                )
            except ValueError as exc:
                raise DataSourceConnectionError("Invalid demo dataset.") from exc

            host = connection["host"]
            port = connection["port"]
            database = connection["database"]
            username = connection["username"]
            password = connection["password"]

        return PostgreSQLConnectionConfig(
            host=host,
            port=port,
            database=database,
            user=username,
            password=password,
        )

    def validate_connection(
        self,
        config: PostgreSQLConnectionConfig,
    ) -> None:
        connector = self._connector_class(config)

        if not connector.test_connection():
            raise DataSourceConnectionError("Unable to connect to the data source.")

        if not connector.has_read_only_permissions():
            raise DataSourceConnectionError(
                "The database user must have read-only permissions."
            )

    def configure(
        self,
        project: Project,
        host: str,
        port: int,
        database: str,
        username: str,
        password: str,
        demo_dataset_key: str | None = None,
    ) -> DataSource:
        config = self.resolve_connection_config(
            host=host,
            port=port,
            database=database,
            username=username,
            password=password,
            demo_dataset_key=demo_dataset_key,
        )

        return self._persist_configuration(
            project=project,
            config=config,
            demo_dataset_key=demo_dataset_key,
        )

    def _persist_configuration(
        self,
        project: Project,
        config: PostgreSQLConnectionConfig,
        demo_dataset_key: str | None = None,
    ) -> DataSource:
        if not settings.PUBLIC_DEMO_MODE:
            demo_dataset_key = None

        data_source, _ = DataSource.objects.get_or_create(
            project=project,
        )

        data_source.host = config.host
        data_source.port = config.port
        data_source.database = config.database
        data_source.username = config.user
        data_source.demo_dataset_key = demo_dataset_key
        data_source.connection_status = DataSource.ConnectionStatus.NOT_TESTED
        data_source.set_password(config.password)

        data_source.save(
            update_fields=[
                "host",
                "port",
                "database",
                "username",
                "demo_dataset_key",
                "connection_status",
                "encrypted_password",
                "updated_at",
            ]
        )

        self._catalog_service.mark_stale(project)
        self._project_service.mark_configuring(project)

        return data_source

    def persist_validated_connection(
        self,
        project: Project,
        config: PostgreSQLConnectionConfig,
        demo_dataset_key: str | None = None,
    ) -> DataSource:
        """Persist a server-resolved, previously validated connection."""
        data_source = self._persist_configuration(
            project=project,
            config=config,
            demo_dataset_key=demo_dataset_key,
        )

        data_source.connection_status = DataSource.ConnectionStatus.CONNECTED
        data_source.last_connection_at = timezone.now()

        data_source.save(
            update_fields=[
                "connection_status",
                "last_connection_at",
                "updated_at",
            ]
        )

        logger.info(
            "Data source connection tested.",
            extra={
                "event": "data_source.connection_tested",
                "project_id": project.id,
                "connection_status": data_source.connection_status,
            },
        )

        return data_source

    def configure_and_test(
        self,
        project: Project,
        host: str,
        port: int,
        database: str,
        username: str,
        password: str,
        demo_dataset_key: str | None = None,
    ) -> DataSource:
        config = self.resolve_connection_config(
            host=host,
            port=port,
            database=database,
            username=username,
            password=password,
            demo_dataset_key=demo_dataset_key,
        )

        self.validate_connection(config)

        return self.persist_validated_connection(
            project=project,
            config=config,
            demo_dataset_key=demo_dataset_key,
        )

    def has_source_changed(
        self,
        data_source: DataSource,
        config: PostgreSQLConnectionConfig,
        demo_dataset_key: str | None = None,
    ) -> bool:
        if settings.PUBLIC_DEMO_MODE:
            return data_source.demo_dataset_key != demo_dataset_key

        return (
            data_source.host != config.host
            or data_source.port != config.port
            or data_source.database != config.database
            or data_source.username != config.user
        )
