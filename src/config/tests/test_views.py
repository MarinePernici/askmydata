from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.authentication.models import UserPreferences


class LandingViewTests(TestCase):
    def test_landing_is_publicly_accessible(self):
        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "landing.html")

    def test_authenticated_user_remains_on_landing(self):
        user = get_user_model().objects.create_user(
            username="landing-user",
            password="test-password",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "landing.html")
        self.assertEqual(response.request["PATH_INFO"], "/")

    def test_anonymous_user_can_switch_to_french(self):
        response = self.client.post(
            reverse("set_language"),
            {
                "language": "fr",
                "next": reverse("landing"),
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.wsgi_request.LANGUAGE_CODE, "fr")

    def test_anonymous_user_sees_french_landing_after_switch(self):
        response = self.client.post(
            reverse("set_language"),
            {
                "language": "fr",
                "next": reverse("landing"),
            },
            follow=True,
        )

        self.assertContains(response, "Comment ça marche")
        self.assertContains(response, "Se connecter")

    def test_authenticated_user_can_switch_language_from_landing(self):
        user = get_user_model().objects.create_user(
            username="marine",
            password="test-password",
        )
        UserPreferences.objects.create(
            user=user,
            language=UserPreferences.Language.FRENCH,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse("set-interface-language"),
            {
                "language": "en",
                "next": reverse("landing"),
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.wsgi_request.LANGUAGE_CODE, "en")

        user.preferences.refresh_from_db()
        self.assertEqual(
            user.preferences.language,
            UserPreferences.Language.ENGLISH,
        )

        self.assertContains(response, "How it works")

    def test_landing_includes_favicon(self):
        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "components/favicon.html")
        self.assertContains(
            response,
            f'<link rel="icon" type="image/x-icon" '
            f'href="{static("images/favicon.ico")}">',
            html=True,
        )


class FaviconViewTests(SimpleTestCase):
    def test_favicon_url(self):
        self.assertEqual(reverse("favicon"), "/favicon.ico")

    def test_favicon_is_publicly_accessible(self):
        response = self.client.get(reverse("favicon"))

        self.assertRedirects(
            response,
            static("images/favicon.ico"),
            status_code=302,
            fetch_redirect_response=False,
        )

    @patch("config.views.static")
    def test_favicon_resolves_static_url_dynamically(self, mock_static):
        mock_static.return_value = "/static/images/favicon.abc123.ico"

        response = self.client.get(reverse("favicon"))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            "/static/images/favicon.abc123.ico",
        )
        mock_static.assert_called_once_with("images/favicon.ico")

    def test_favicon_component_renders_static_icon(self):
        html = render_to_string("components/favicon.html")

        self.assertInHTML(
            f'<link rel="icon" type="image/x-icon" '
            f'href="{static("images/favicon.ico")}">',
            html,
        )

    @override_settings(
        ALLOWED_HOSTS=["demo.example.com"],
        SECURE_SSL_REDIRECT=True,
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    )
    def test_favicon_accepts_secure_forwarded_requests(self):
        response = self.client.get(
            reverse("favicon"),
            HTTP_HOST="demo.example.com",
            HTTP_X_FORWARDED_PROTO="https",
        )

        self.assertRedirects(
            response,
            static("images/favicon.ico"),
            status_code=302,
            fetch_redirect_response=False,
        )


@override_settings(PUBLIC_DEMO_MODE=False)
class HealthCheckViewTests(TestCase):
    def test_liveness_returns_ok(self):
        response = self.client.get(reverse("health-live"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_readiness_returns_ok_when_database_is_available(self):
        response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    @patch("config.views.connection.cursor")
    def test_readiness_returns_unavailable_when_database_is_unavailable(
        self,
        mock_cursor,
    ):
        mock_cursor.side_effect = OperationalError("database unavailable")

        response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})

    @override_settings(
        ALLOWED_HOSTS=["demo.example.com"],
        SECURE_SSL_REDIRECT=True,
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    )
    def test_readiness_redirects_insecure_requests(self):
        response = self.client.get(
            reverse("health-ready"),
            HTTP_HOST="demo.example.com",
        )

        self.assertEqual(response.status_code, 301)
        self.assertEqual(
            response["Location"],
            "https://demo.example.com/health/ready/",
        )

    @override_settings(
        ALLOWED_HOSTS=["demo.example.com"],
        SECURE_SSL_REDIRECT=True,
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    )
    def test_readiness_accepts_secure_forwarded_requests(self):
        response = self.client.get(
            reverse("health-ready"),
            HTTP_HOST="demo.example.com",
            HTTP_X_FORWARDED_PROTO="https",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    @patch("config.views.is_demo_database_available")
    def test_readiness_does_not_check_demo_database_in_standard_mode(
        self,
        mock_demo_database,
    ):
        mock_demo_database.return_value = False

        response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        mock_demo_database.assert_not_called()

    @override_settings(PUBLIC_DEMO_MODE=True)
    @patch("config.views.is_demo_database_available")
    def test_readiness_returns_ok_when_demo_database_is_available(
        self,
        mock_demo_database,
    ):
        mock_demo_database.return_value = True

        response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        mock_demo_database.assert_called_once_with()

    @override_settings(PUBLIC_DEMO_MODE=True)
    @patch("config.views.is_demo_database_available")
    def test_readiness_returns_unavailable_when_demo_database_is_unavailable(
        self,
        mock_demo_database,
    ):
        mock_demo_database.return_value = False

        response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
        mock_demo_database.assert_called_once_with()

    @override_settings(PUBLIC_DEMO_MODE=True)
    @patch("config.views.is_demo_database_available")
    @patch("config.views.connection.cursor")
    def test_readiness_skips_demo_check_when_application_database_is_unavailable(
        self,
        mock_cursor,
        mock_demo_database,
    ):
        mock_cursor.side_effect = OperationalError("Application database unavailable.")

        response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
        mock_demo_database.assert_not_called()

    @override_settings(PUBLIC_DEMO_MODE=True)
    @patch("config.views.is_demo_database_available")
    @patch("config.views.connection.cursor")
    def test_liveness_does_not_check_database_dependencies(
        self,
        mock_cursor,
        mock_demo_database,
    ):
        mock_cursor.side_effect = OperationalError("Application database unavailable.")
        mock_demo_database.return_value = False

        response = self.client.get(reverse("health-live"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        mock_cursor.assert_not_called()
        mock_demo_database.assert_not_called()

    @override_settings(
        PUBLIC_DEMO_MODE=True,
        ALLOWED_HOSTS=["demo.example.com"],
        SECURE_SSL_REDIRECT=True,
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    )
    @patch("config.views.is_demo_database_available")
    def test_demo_readiness_accepts_secure_forwarded_requests(
        self,
        mock_demo_database,
    ):
        mock_demo_database.return_value = True

        response = self.client.get(
            reverse("health-ready"),
            HTTP_HOST="demo.example.com",
            HTTP_X_FORWARDED_PROTO="https",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        mock_demo_database.assert_called_once_with()
