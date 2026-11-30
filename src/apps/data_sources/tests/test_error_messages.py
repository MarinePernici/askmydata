from django.test import SimpleTestCase
from django.utils.translation import override

from apps.data_sources.error_messages import get_safe_interface_error_message
from apps.data_sources.exceptions import DataSourceConnectionError


class DataSourceErrorMessagesTests(SimpleTestCase):
    def test_known_error_messages_in_english(self):
        messages = (
            "A demo dataset must be selected.",
            "Invalid demo dataset.",
            "Unable to connect to the data source.",
            "The database user must have read-only permissions.",
        )

        with override("en"):
            for message in messages:
                with self.subTest(message=message):
                    exc = DataSourceConnectionError(message)

                    self.assertEqual(
                        get_safe_interface_error_message(exc),
                        message,
                    )

    def test_known_error_messages_in_french(self):
        messages = (
            (
                "A demo dataset must be selected.",
                "Un jeu de données de démonstration doit être sélectionné.",
            ),
            (
                "Invalid demo dataset.",
                "Jeu de données de démonstration invalide.",
            ),
            (
                "Unable to connect to the data source.",
                "Impossible de se connecter à la source de données.",
            ),
            (
                "The database user must have read-only permissions.",
                "L’utilisateur de la base de données doit disposer de droits en lecture seule.",
            ),
        )

        with override("fr"):
            for message, expected in messages:
                with self.subTest(message=message):
                    exc = DataSourceConnectionError(message)

                    self.assertEqual(
                        get_safe_interface_error_message(exc),
                        expected,
                    )

    def test_unknown_error_returns_safe_english_message(self):
        exc = DataSourceConnectionError(
            "Connection failed: host=internal-db password=test-secret"
        )

        with override("en"):
            message = get_safe_interface_error_message(exc)

        self.assertEqual(
            message,
            "Unable to configure the data source. Please try again.",
        )
        self.assertNotIn("internal-db", message)
        self.assertNotIn("test-secret", message)

    def test_unknown_error_returns_safe_french_message(self):
        exc = DataSourceConnectionError(
            "Connection failed: host=internal-db password=test-secret"
        )

        with override("fr"):
            message = get_safe_interface_error_message(exc)

        self.assertEqual(
            message,
            "Impossible de configurer la source de données. Veuillez réessayer.",
        )
        self.assertNotIn("internal-db", message)
        self.assertNotIn("test-secret", message)
