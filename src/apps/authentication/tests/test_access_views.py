from django.templatetags.static import static
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.authentication.models import AccessRequest


@override_settings(PUBLIC_DEMO_MODE=True)
class AccessRequestViewTests(TestCase):
    def test_request_access_page_is_public(self):
        response = self.client.get(reverse("request-access"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "authentication/request_access.html",
        )
        self.assertTemplateUsed(response, "components/favicon.html")
        self.assertContains(
            response,
            f'<link rel="icon" type="image/x-icon" '
            f'href="{static("images/favicon.ico")}">',
            html=True,
        )

    def test_access_request_success_page_is_public(self):
        response = self.client.get(reverse("access-request-success"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "authentication/access_request_success.html",
        )
        self.assertTemplateUsed(response, "components/favicon.html")
        self.assertContains(
            response,
            f'<link rel="icon" type="image/x-icon" '
            f'href="{static("images/favicon.ico")}">',
            html=True,
        )

    def test_valid_access_request_creates_pending_request(self):
        response = self.client.post(
            reverse("request-access"),
            {
                "first_name": "Alice",
                "last_name": "Martin",
                "email": "Alice.Martin@Example.com",
                "reason": "I would like to explore the demo.",
            },
        )

        self.assertRedirects(
            response,
            reverse("access-request-success"),
        )

        self.assertEqual(AccessRequest.objects.count(), 1)

        access_request = AccessRequest.objects.get()

        self.assertEqual(access_request.first_name, "Alice")
        self.assertEqual(access_request.last_name, "Martin")
        self.assertEqual(access_request.email, "alice.martin@example.com")
        self.assertEqual(access_request.status, AccessRequest.Status.PENDING)
        self.assertIsNone(access_request.invitation)

    def test_duplicate_pending_access_request_is_rejected(self):
        AccessRequest.objects.create(
            first_name="Alice",
            last_name="Martin",
            email="alice@example.com",
            reason="First request",
        )

        response = self.client.post(
            reverse("request-access"),
            {
                "first_name": "Alice",
                "last_name": "Martin",
                "email": "ALICE@EXAMPLE.COM",
                "reason": "Second request",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "authentication/request_access.html",
        )

        self.assertFormError(
            response.context["form"],
            "email",
            "An access request is already pending for this email.",
        )

        self.assertEqual(AccessRequest.objects.count(), 1)

    def test_access_request_with_missing_fields_is_rejected(self):
        response = self.client.post(
            reverse("request-access"),
            {
                "first_name": "Alice",
                "last_name": "",
                "email": "alice@example.com",
                "reason": "",
            },
        )

        self.assertEqual(response.status_code, 200)

        form = response.context["form"]

        self.assertIn("last_name", form.errors)
        self.assertIn("reason", form.errors)

        self.assertFalse(AccessRequest.objects.exists())

    @override_settings(
        DEMO_MAX_PROJECTS_PER_USER=7,
        DEMO_MAX_DAILY_QUESTIONS=42,
        DEMO_MAX_DAILY_CATALOG_BUILDS=13,
        DEMO_MAX_QUESTION_LENGTH=3500,
    )
    def test_request_access_displays_configured_usage_limits(self):
        response = self.client.get(reverse("request-access"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["demo_limits"],
            {
                "max_projects": 7,
                "daily_questions": 42,
                "daily_catalog_builds": 13,
                "max_question_length": 3500,
            },
        )

        for limit in (7, 42, 13, 3500):
            with self.subTest(limit=limit):
                self.assertContains(response, f">{limit}<")

    @override_settings(CONTACT_EMAIL="contact@example.com")
    def test_request_access_displays_configured_contact_email(self):
        response = self.client.get(reverse("request-access"))

        self.assertContains(
            response,
            'href="mailto:contact@example.com"',
        )

    @override_settings(CONTACT_EMAIL="")
    def test_request_access_hides_contact_link_when_not_configured(self):
        response = self.client.get(reverse("request-access"))

        self.assertNotContains(response, 'href="mailto:')


@override_settings(PUBLIC_DEMO_MODE=False)
class StandardAccessRequestViewTests(TestCase):
    def test_request_access_page_is_unavailable(self):
        response = self.client.get(reverse("request-access"))

        self.assertEqual(response.status_code, 404)

    def test_access_request_success_page_is_unavailable(self):
        response = self.client.get(reverse("access-request-success"))

        self.assertEqual(response.status_code, 404)

    def test_access_request_submission_is_rejected(self):
        response = self.client.post(
            reverse("request-access"),
            {
                "first_name": "Alice",
                "last_name": "Martin",
                "email": "alice@example.com",
                "reason": "I would like to explore the demo.",
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(AccessRequest.objects.exists())
