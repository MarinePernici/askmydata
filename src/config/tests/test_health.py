from unittest.mock import patch

import psycopg
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from config.health import is_demo_database_available


class DemoDatabaseHealthTests(SimpleTestCase):
    def setUp(self):
        self.config = {
            "host": "demo-db",
            "port": 5432,
            "database": "pagila",
            "username": "pagila_readonly",
            "password": "test-secret",
        }

    @patch("config.health.psycopg.connect")
    @patch("config.health.get_demo_dataset_connection")
    def test_returns_true_when_database_is_available(
        self,
        mock_get_config,
        mock_connect,
    ):
        mock_get_config.return_value = self.config

        connection = mock_connect.return_value.__enter__.return_value
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (1,)

        self.assertTrue(is_demo_database_available())

        cursor.execute.assert_called_once_with("SELECT 1")
        cursor.fetchone.assert_called_once_with()

    @patch("config.health.psycopg.connect")
    @patch("config.health.get_demo_dataset_connection")
    def test_uses_reference_dataset_and_connection_timeouts(
        self,
        mock_get_config,
        mock_connect,
    ):
        mock_get_config.return_value = self.config

        self.assertTrue(is_demo_database_available())

        mock_get_config.assert_called_once_with("pagila")

        mock_connect.assert_called_once_with(
            host="demo-db",
            port=5432,
            dbname="pagila",
            user="pagila_readonly",
            password="test-secret",
            connect_timeout=2,
            options="-c statement_timeout=1000",
            autocommit=True,
        )

    @patch("config.health.psycopg.connect")
    @patch("config.health.get_demo_dataset_connection")
    def test_returns_false_when_configuration_is_missing(
        self,
        mock_get_config,
        mock_connect,
    ):
        mock_get_config.side_effect = ImproperlyConfigured(
            "Missing demo dataset password."
        )

        self.assertFalse(is_demo_database_available())

        mock_connect.assert_not_called()

    @patch("config.health.psycopg.connect")
    @patch("config.health.get_demo_dataset_connection")
    def test_returns_false_when_database_is_unavailable(
        self,
        mock_get_config,
        mock_connect,
    ):
        mock_get_config.return_value = self.config
        mock_connect.side_effect = psycopg.OperationalError("Connection refused.")

        self.assertFalse(is_demo_database_available())

    @patch("config.health.psycopg.connect")
    @patch("config.health.get_demo_dataset_connection")
    def test_returns_false_when_authentication_fails(
        self,
        mock_get_config,
        mock_connect,
    ):
        mock_get_config.return_value = self.config
        mock_connect.side_effect = psycopg.errors.InvalidPassword(
            "Authentication failed."
        )

        self.assertFalse(is_demo_database_available())

    @patch("config.health.psycopg.connect")
    @patch("config.health.get_demo_dataset_connection")
    def test_returns_false_when_query_times_out(
        self,
        mock_get_config,
        mock_connect,
    ):
        mock_get_config.return_value = self.config

        connection = mock_connect.return_value.__enter__.return_value
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.execute.side_effect = psycopg.errors.QueryCanceled("Statement timeout.")

        self.assertFalse(is_demo_database_available())

    @patch("config.health.psycopg.connect")
    @patch("config.health.get_demo_dataset_connection")
    def test_returns_false_when_query_fails(
        self,
        mock_get_config,
        mock_connect,
    ):
        mock_get_config.return_value = self.config

        connection = mock_connect.return_value.__enter__.return_value
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.execute.side_effect = psycopg.DatabaseError("Query execution failed.")

        self.assertFalse(is_demo_database_available())
