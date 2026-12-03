from django.test import SimpleTestCase, override_settings

from apps.projects.forms import (
    BusinessContextForm,
    ProjectForm,
    ProjectInfoForm,
)


@override_settings(PUBLIC_DEMO_MODE=False)
class ProjectFormTests(SimpleTestCase):
    def test_business_context_is_optional(self):
        form = ProjectForm(
            data={"name": "Test project"},
        )

        self.assertTrue(form.is_valid())
        self.assertEqual(
            form.cleaned_data["business_context"],
            "",
        )

    def test_business_context_accepts_valid_value(self):
        form = ProjectForm(
            data={
                "name": "Test project",
                "business_context": "All matches are badminton matches.",
            },
        )

        self.assertTrue(form.is_valid())
        self.assertEqual(
            form.cleaned_data["business_context"],
            "All matches are badminton matches.",
        )

    def test_business_context_accepts_maximum_length(self):
        form = ProjectForm(
            data={
                "name": "Test project",
                "business_context": "a" * 2000,
            },
        )

        self.assertTrue(form.is_valid())

    def test_business_context_rejects_excessive_length(self):
        form = ProjectForm(
            data={
                "name": "Test project",
                "business_context": "a" * 2001,
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn("business_context", form.errors)

    def test_business_context_strips_surrounding_whitespace(self):
        form = ProjectForm(
            data={
                "name": "Test project",
                "business_context": "  Customer orders.  ",
            },
        )

        self.assertTrue(form.is_valid())
        self.assertEqual(
            form.cleaned_data["business_context"],
            "Customer orders.",
        )

    @override_settings(PUBLIC_DEMO_MODE=True)
    def test_public_demo_omits_business_context_field(self):
        form = ProjectForm()

        self.assertNotIn("business_context", form.fields)

    @override_settings(PUBLIC_DEMO_MODE=True)
    def test_public_demo_ignores_submitted_business_context(self):
        form = ProjectForm(
            data={
                "name": "Demo project",
                "business_context": "Unauthorized context.",
            },
        )

        self.assertTrue(form.is_valid())
        self.assertNotIn(
            "business_context",
            form.cleaned_data,
        )


@override_settings(PUBLIC_DEMO_MODE=False)
class ProjectInfoFormTests(SimpleTestCase):
    def test_contains_only_project_information_fields(self):
        form = ProjectInfoForm()

        self.assertEqual(
            set(form.fields),
            {"name", "description"},
        )

    def test_name_is_required(self):
        form = ProjectInfoForm(data={})

        self.assertFalse(form.is_valid())
        self.assertIn("name", form.errors)

    def test_description_is_optional(self):
        form = ProjectInfoForm(
            data={"name": "Test project"},
        )

        self.assertTrue(form.is_valid())
        self.assertEqual(
            form.cleaned_data["description"],
            "",
        )

    def test_ignores_submitted_business_context(self):
        form = ProjectInfoForm(
            data={
                "name": "Test project",
                "business_context": "Unexpected context.",
            },
        )

        self.assertTrue(form.is_valid())
        self.assertNotIn(
            "business_context",
            form.cleaned_data,
        )


@override_settings(PUBLIC_DEMO_MODE=False)
class BusinessContextFormTests(SimpleTestCase):
    def test_contains_only_business_context_field(self):
        form = BusinessContextForm()

        self.assertEqual(
            set(form.fields),
            {"business_context"},
        )

    def test_business_context_is_optional(self):
        form = BusinessContextForm(data={})

        self.assertTrue(form.is_valid())
        self.assertEqual(
            form.cleaned_data["business_context"],
            "",
        )

    def test_accepts_maximum_length(self):
        form = BusinessContextForm(
            data={"business_context": "a" * 2000},
        )

        self.assertTrue(form.is_valid())

    def test_rejects_excessive_length(self):
        form = BusinessContextForm(
            data={"business_context": "a" * 2001},
        )

        self.assertFalse(form.is_valid())
        self.assertIn(
            "business_context",
            form.errors,
        )

    @override_settings(PUBLIC_DEMO_MODE=True)
    def test_public_demo_omits_business_context_field(self):
        form = BusinessContextForm()

        self.assertNotIn(
            "business_context",
            form.fields,
        )

    @override_settings(PUBLIC_DEMO_MODE=True)
    def test_public_demo_ignores_submitted_business_context(self):
        form = BusinessContextForm(
            data={
                "business_context": "Unauthorized context.",
            },
        )

        self.assertTrue(form.is_valid())
        self.assertNotIn(
            "business_context",
            form.cleaned_data,
        )
