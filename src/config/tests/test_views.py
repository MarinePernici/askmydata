from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.authentication.models import UserPreferences
from config.demo_datasets import DEMO_DATASETS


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

    @override_settings(PUBLIC_DEMO_MODE=False)
    def test_standard_landing_does_not_offer_demo_access(self):
        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response,
            f'href="{reverse("request-access")}"',
        )
        self.assertNotContains(response, "Public Demo")
        self.assertContains(
            response,
            f'href="{reverse("login")}"',
        )

    @override_settings(PUBLIC_DEMO_MODE=True)
    def test_demo_landing_offers_demo_access_and_datasets(self):
        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'href="{reverse("request-access")}"',
        )

        for dataset in DEMO_DATASETS.values():
            with self.subTest(dataset=dataset.key):
                self.assertContains(response, dataset.label)

    @override_settings(CONTACT_EMAIL="contact@example.com")
    def test_landing_displays_configured_contact_email(self):
        response = self.client.get(reverse("landing"))

        self.assertContains(
            response,
            'href="mailto:contact@example.com"',
        )

    @override_settings(CONTACT_EMAIL="")
    def test_landing_hides_contact_link_when_not_configured(self):
        response = self.client.get(reverse("landing"))

        self.assertNotContains(response, 'href="mailto:')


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


@override_settings(PUBLIC_DEMO_MODE=False)
class StandardDatasetViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="standard-dataset-user",
            password="test-password",
        )

    def test_anonymous_user_cannot_access_datasets(self):
        response = self.client.get(reverse("demo-datasets"))

        self.assertEqual(response.status_code, 404)

    def test_authenticated_user_cannot_access_datasets(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertEqual(response.status_code, 404)

    def test_head_request_returns_not_found(self):
        self.client.force_login(self.user)

        response = self.client.head(reverse("demo-datasets"))

        self.assertEqual(response.status_code, 404)

    def test_sidebar_does_not_include_datasets_link(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("landing"))

        html = render_to_string(
            "components/sidebar.html",
            request=response.wsgi_request,
        )

        self.assertNotIn(
            f'href="{reverse("demo-datasets")}"',
            html,
        )


@override_settings(PUBLIC_DEMO_MODE=True)
class DemoDatasetViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="demo-dataset-user",
            password="test-password",
        )

        UserPreferences.objects.create(
            user=cls.user,
            language=UserPreferences.Language.ENGLISH,
        )

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("demo-datasets"))

        self.assertRedirects(
            response,
            f"{reverse(settings.LOGIN_URL)}?next={reverse('demo-datasets')}",
            fetch_redirect_response=False,
        )

    def test_authenticated_user_can_access_datasets(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "datasets/index.html")

    def test_pagila_is_selected_by_default(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertEqual(response.context["active_dataset"], "pagila")
        self.assertTemplateUsed(response, "datasets/_pagila.html")

    def test_all_datasets_are_available_in_navigation(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertEqual(
            {dataset["key"] for dataset in response.context["datasets"]},
            set(DEMO_DATASETS),
        )

        for dataset_key in DEMO_DATASETS:
            with self.subTest(dataset_key=dataset_key):
                self.assertContains(
                    response,
                    f'href="{reverse("demo-datasets")}?dataset={dataset_key}"',
                )

    def test_each_dataset_renders_its_own_template(self):
        self.client.force_login(self.user)

        for dataset_key in DEMO_DATASETS:
            with self.subTest(dataset_key=dataset_key):
                response = self.client.get(
                    reverse("demo-datasets"),
                    {"dataset": dataset_key},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.context["active_dataset"],
                    dataset_key,
                )
                self.assertTemplateUsed(
                    response,
                    f"datasets/_{dataset_key}.html",
                )

    def test_unknown_dataset_returns_not_found(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("demo-datasets"),
            {"dataset": "unknown"},
        )

        self.assertEqual(response.status_code, 404)

    def test_invalid_dataset_paths_are_rejected(self):
        self.client.force_login(self.user)

        for dataset_key in ("../base", "../../settings", ""):
            with self.subTest(dataset_key=dataset_key):
                response = self.client.get(
                    reverse("demo-datasets"),
                    {"dataset": dataset_key},
                )

                self.assertEqual(response.status_code, 404)

    def test_head_request_is_allowed(self):
        self.client.force_login(self.user)

        response = self.client.head(reverse("demo-datasets"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"")

    def test_unsafe_http_methods_are_rejected(self):
        self.client.force_login(self.user)

        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(
                    reverse("demo-datasets"),
                )

                self.assertEqual(response.status_code, 405)

    def test_sidebar_includes_datasets_link(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertContains(
            response,
            f'href="{reverse("demo-datasets")}"',
        )

    def test_anonymous_sidebar_does_not_include_datasets_link(self):
        response = self.client.get(reverse("landing"))

        html = render_to_string(
            "components/sidebar.html",
            request=response.wsgi_request,
        )

        self.assertNotIn(
            f'href="{reverse("demo-datasets")}"',
            html,
        )

    def test_dataset_navigation_only_exposes_public_metadata(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertCountEqual(
            response.context["datasets"],
            [
                {
                    "key": dataset.key,
                    "label": dataset.label,
                }
                for dataset in DEMO_DATASETS.values()
            ],
        )

    @patch.dict("os.environ", {"DEMO_EEG_PASSWORD": "test-secret"})
    def test_database_password_is_not_exposed(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertNotContains(response, "test-secret")

    @patch.dict("os.environ", {"DEMO_EEG_PASSWORD": ""})
    def test_dataset_page_does_not_require_database_credentials(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertEqual(response.status_code, 200)

    def test_dataset_page_is_available_in_french(self):
        self.user.preferences.language = UserPreferences.Language.FRENCH
        self.user.preferences.save(update_fields=["language"])
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.wsgi_request.LANGUAGE_CODE, "fr")
        self.assertContains(response, "Explorer les jeux de données")

    def test_datasets_are_displayed_in_expected_order(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("demo-datasets"))

        self.assertEqual(
            [dataset["key"] for dataset in response.context["datasets"]],
            ["pagila", "olist", "badminton", "eeg"],
        )
