import psycopg
from django.core.exceptions import ImproperlyConfigured

from config.demo_datasets import get_demo_dataset_connection

DEMO_HEALTH_CHECK_DATASET = "pagila"
DEMO_HEALTH_CHECK_CONNECT_TIMEOUT = 2
DEMO_HEALTH_CHECK_STATEMENT_TIMEOUT_MS = 1000


def is_demo_database_available() -> bool:
    """Check demo database availability using a reference dataset."""
    try:
        config = get_demo_dataset_connection(
            DEMO_HEALTH_CHECK_DATASET,
        )

        with (
            psycopg.connect(
                host=config["host"],
                port=config["port"],
                dbname=config["database"],
                user=config["username"],
                password=config["password"],
                connect_timeout=DEMO_HEALTH_CHECK_CONNECT_TIMEOUT,
                options=(
                    f"-c statement_timeout={DEMO_HEALTH_CHECK_STATEMENT_TIMEOUT_MS}"
                ),
                autocommit=True,
            ) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute("SELECT 1")
            cursor.fetchone()

    except (ImproperlyConfigured, psycopg.Error):
        return False

    return True
