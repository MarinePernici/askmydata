from django.contrib.messages import Message, constants
from django.template.loader import render_to_string
from django.test import SimpleTestCase


class AlertTemplateTests(SimpleTestCase):
    def test_alert_style_and_role_match_message_level(self):
        cases = (
            (constants.SUCCESS, "alert-success", "status"),
            (constants.ERROR, "alert-error", "alert"),
            (constants.WARNING, "alert-warning", "alert"),
            (constants.INFO, "alert-info", "status"),
            (constants.DEBUG, "alert-info", "status"),
        )

        for level, css_class, role in cases:
            with self.subTest(level=level):
                html = render_to_string(
                    "components/alert.html",
                    {
                        "message": Message(level, "Test message"),
                        "DEFAULT_MESSAGE_LEVELS": constants.DEFAULT_LEVELS,
                    },
                )

                self.assertInHTML(
                    f'<div class="alert {css_class}" role="{role}">'
                    "<p>Test message</p>"
                    "</div>",
                    html,
                )

    def test_alert_escapes_message_content(self):
        html = render_to_string(
            "components/alert.html",
            {
                "message": Message(
                    constants.ERROR,
                    "<script>alert(1)</script>",
                ),
                "DEFAULT_MESSAGE_LEVELS": constants.DEFAULT_LEVELS,
            },
        )

        self.assertNotIn("<script>", html)
        self.assertIn(
            "&lt;script&gt;alert(1)&lt;/script&gt;",
            html,
        )

    def test_messages_component_renders_all_messages(self):
        html = render_to_string(
            "components/messages.html",
            {
                "messages": [
                    Message(constants.SUCCESS, "Operation completed."),
                    Message(constants.ERROR, "Operation failed."),
                ],
                "DEFAULT_MESSAGE_LEVELS": constants.DEFAULT_LEVELS,
            },
        )

        self.assertIn('class="alert-list"', html)
        self.assertIn('class="alert alert-success"', html)
        self.assertIn('class="alert alert-error"', html)
        self.assertIn("Operation completed.", html)
        self.assertIn("Operation failed.", html)

    def test_messages_component_is_empty_without_messages(self):
        html = render_to_string(
            "components/messages.html",
            {"messages": []},
        )

        self.assertEqual(html.strip(), "")
