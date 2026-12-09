from django.test import TestCase

from apps.conversations.models import Conversation, Message
from apps.conversations.services import (
    MAX_HISTORY_RESULT_PREVIEWS,
    ConversationService,
)
from apps.projects.tests.factories import create_test_project
from apps.runs.models import QuestionRun
from query_engine.result_serializer import MAX_PREVIEW_BYTES
from query_engine.types import ConversationMessage


class ConversationServiceTests(TestCase):
    def setUp(self):
        self.project = create_test_project(
            name="Test project",
        )

        self.conversation = Conversation.objects.create(
            project=self.project,
            title="Test conversation",
        )

        self.service = ConversationService()

    def create_completed_exchange(
        self,
        value="health_beauty",
        catalog_version=1,
        status=QuestionRun.Status.COMPLETED,
        conversation=None,
    ):
        conversation = conversation or self.conversation

        user_message = self.service.add_message(
            conversation=conversation,
            role=Message.Role.USER,
            content="What is the top category?",
        )

        assistant_message = self.service.add_message(
            conversation=conversation,
            role=Message.Role.ASSISTANT,
            content="The top category is Health & beauty.",
        )

        return QuestionRun.objects.create(
            project=conversation.project,
            conversation=conversation,
            user_message=user_message,
            assistant_message=assistant_message,
            status=status,
            catalog_version=catalog_version,
            result_preview={
                "columns": ["category"],
                "rows": [[value]],
                "row_count": 1,
                "truncated": False,
            },
        )

    def test_add_message_uses_sequence_one_for_first_message(self):
        message = self.service.add_message(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="First message",
        )

        self.assertEqual(
            message.sequence_number,
            1,
        )

    def test_add_message_uses_next_sequence_number(self):
        self.service.add_message(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="First message",
        )

        message = self.service.add_message(
            conversation=self.conversation,
            role=Message.Role.ASSISTANT,
            content="Second message",
        )

        self.assertEqual(
            message.sequence_number,
            2,
        )

    def test_add_message_uses_highest_sequence_after_deletion(self):
        Message.objects.create(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="First message",
            sequence_number=1,
        )

        second_message = Message.objects.create(
            conversation=self.conversation,
            role=Message.Role.ASSISTANT,
            content="Second message",
            sequence_number=2,
        )

        Message.objects.create(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="Third message",
            sequence_number=3,
        )

        second_message.delete()

        message = self.service.add_message(
            conversation=self.conversation,
            role=Message.Role.ASSISTANT,
            content="New message",
        )

        self.assertEqual(
            message.sequence_number,
            4,
        )

    def test_get_history_returns_messages_in_sequence_order(self):
        Message.objects.create(
            conversation=self.conversation,
            role=Message.Role.ASSISTANT,
            content="Second message",
            sequence_number=2,
        )

        Message.objects.create(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="First message",
            sequence_number=1,
        )

        history = self.service.get_history(
            conversation=self.conversation,
        )

        self.assertEqual(
            history,
            (
                ConversationMessage(
                    role="user",
                    content="First message",
                ),
                ConversationMessage(
                    role="assistant",
                    content="Second message",
                ),
            ),
        )

    def test_get_history_limits_to_most_recent_messages(self):
        for sequence_number in range(1, 26):
            Message.objects.create(
                conversation=self.conversation,
                role=Message.Role.USER,
                content=f"Message {sequence_number}",
                sequence_number=sequence_number,
            )

        history = self.service.get_history(
            conversation=self.conversation,
            max_messages=20,
        )

        self.assertEqual(len(history), 20)

        self.assertEqual(
            history[0].content,
            "Message 6",
        )
        self.assertEqual(
            history[-1].content,
            "Message 25",
        )

    def test_get_history_uses_default_limit(self):
        for sequence_number in range(1, 26):
            Message.objects.create(
                conversation=self.conversation,
                role=Message.Role.USER,
                content=f"Message {sequence_number}",
                sequence_number=sequence_number,
            )

        history = self.service.get_history(
            conversation=self.conversation,
        )

        self.assertEqual(len(history), 20)
        self.assertEqual(history[0].content, "Message 6")
        self.assertEqual(history[-1].content, "Message 25")

    def test_get_history_excludes_failed_question_and_error_message(self):
        previous_question = Message.objects.create(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="How many customers are there?",
            sequence_number=1,
        )

        previous_answer = Message.objects.create(
            conversation=self.conversation,
            role=Message.Role.ASSISTANT,
            content="There are 599 customers.",
            sequence_number=2,
        )

        failed_question = Message.objects.create(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="Show me the latest payments.",
            sequence_number=3,
        )

        error_message = Message.objects.create(
            conversation=self.conversation,
            role=Message.Role.ASSISTANT,
            content="Unable to process your question.",
            sequence_number=4,
        )

        QuestionRun.objects.create(
            project=self.project,
            conversation=self.conversation,
            user_message=failed_question,
            assistant_message=error_message,
            status=QuestionRun.Status.FAILED,
        )

        history = self.service.get_history(
            conversation=self.conversation,
        )

        self.assertEqual(
            history,
            (
                ConversationMessage(
                    role=Message.Role.USER,
                    content=previous_question.content,
                ),
                ConversationMessage(
                    role=Message.Role.ASSISTANT,
                    content=previous_answer.content,
                ),
            ),
        )

        self.assertEqual(self.conversation.messages.count(), 4)

    def test_create_conversation_for_project(self):
        conversation = self.service.create_conversation(
            project=self.project,
            title="Sales analysis",
        )

        self.assertEqual(
            conversation.project,
            self.project,
        )
        self.assertEqual(
            conversation.title,
            "Sales analysis",
        )
        self.assertEqual(
            conversation.status,
            Conversation.Status.ACTIVE,
        )

    def test_set_title_from_question_sets_title_when_conversation_has_no_title(self):
        conversation = self.service.create_conversation(
            project=self.project,
        )

        self.service.set_title_from_question(
            conversation=conversation,
            question="How many customers do we have?",
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.title,
            "How many customers do we have?",
        )

    def test_set_title_from_question_preserves_existing_title(self):
        conversation = self.service.create_conversation(
            project=self.project,
            title="Sales analysis",
        )

        self.service.set_title_from_question(
            conversation=conversation,
            question="How many customers do we have?",
        )

        conversation.refresh_from_db()

        self.assertEqual(
            conversation.title,
            "Sales analysis",
        )

    def test_set_title_from_question_truncates_long_question(self):
        conversation = self.service.create_conversation(
            project=self.project,
        )

        question = "A" * 100

        self.service.set_title_from_question(
            conversation=conversation,
            question=question,
        )

        conversation.refresh_from_db()

        self.assertEqual(
            len(conversation.title),
            80,
        )
        self.assertTrue(
            conversation.title.endswith("…"),
        )

    def test_add_message_updates_conversation_updated_at(self):
        conversation = self.service.create_conversation(
            project=self.project,
            title="Sales analysis",
        )

        previous_updated_at = conversation.updated_at

        self.service.add_message(
            conversation=conversation,
            role=Message.Role.USER,
            content="How many customers do we have?",
        )

        conversation.refresh_from_db()

        self.assertGreater(
            conversation.updated_at,
            previous_updated_at,
        )

    def test_add_message_moves_conversation_to_most_recent(self):
        older = self.service.create_conversation(
            project=self.project,
            title="Older",
        )
        newer = self.service.create_conversation(
            project=self.project,
            title="Newer",
        )

        self.service.add_message(
            conversation=older,
            role=Message.Role.USER,
            content="New activity",
        )

        conversations = self.service.list_conversations(
            project=self.project,
        )

        self.assertLess(
            list(conversations).index(older),
            list(conversations).index(newer),
        )

    def test_list_conversations_returns_project_conversations_most_recent_first(self):
        older = Conversation.objects.create(
            project=self.project,
            title="Older",
        )
        newer = Conversation.objects.create(
            project=self.project,
            title="Newer",
        )

        other_project = create_test_project(
            name="Other project",
        )
        Conversation.objects.create(
            project=other_project,
            title="Other",
        )

        conversations = self.service.list_conversations(
            project=self.project,
        )

        self.assertEqual(
            list(conversations),
            [
                newer,
                older,
                self.conversation,
            ],
        )

    def test_get_conversation_returns_conversation_for_project(self):
        conversation = self.service.get_conversation(
            project=self.project,
            conversation_id=self.conversation.id,
        )

        self.assertEqual(
            conversation,
            self.conversation,
        )

    def test_get_conversation_rejects_conversation_from_another_project(self):
        other_project = create_test_project(
            name="Other project",
        )

        with self.assertRaises(Conversation.DoesNotExist):
            self.service.get_conversation(
                project=other_project,
                conversation_id=self.conversation.id,
            )

    def test_get_history_includes_matching_result_preview(self):
        run = self.create_completed_exchange(
            catalog_version=2,
        )

        history = self.service.get_history(
            conversation=self.conversation,
            catalog_version=2,
        )

        self.assertEqual(len(history), 2)
        self.assertIsNone(history[0].result_preview)
        self.assertEqual(
            history[1].result_preview,
            run.result_preview,
        )
        self.assertEqual(
            history[1].content,
            "The top category is Health & beauty.",
        )

    def test_get_history_excludes_outdated_result_preview(self):
        self.create_completed_exchange(
            catalog_version=1,
        )

        history = self.service.get_history(
            conversation=self.conversation,
            catalog_version=2,
        )

        self.assertEqual(len(history), 2)
        self.assertIsNone(history[1].result_preview)

    def test_get_history_excludes_unversioned_result_preview(self):
        self.create_completed_exchange(
            catalog_version=None,
        )

        history = self.service.get_history(
            conversation=self.conversation,
            catalog_version=1,
        )

        self.assertEqual(len(history), 2)
        self.assertIsNone(history[1].result_preview)

    def test_get_history_without_catalog_version_excludes_previews(self):
        self.create_completed_exchange(
            catalog_version=1,
        )

        history = self.service.get_history(
            conversation=self.conversation,
        )

        self.assertEqual(len(history), 2)
        self.assertIsNone(history[1].result_preview)

    def test_get_history_excludes_non_completed_result_previews(self):
        statuses = (
            QuestionRun.Status.PENDING,
            QuestionRun.Status.RUNNING,
            QuestionRun.Status.NEEDS_CLARIFICATION,
            QuestionRun.Status.REJECTED,
            QuestionRun.Status.ABANDONED,
            QuestionRun.Status.FAILED,
        )

        for status in statuses:
            self.create_completed_exchange(
                status=status,
            )

        history = self.service.get_history(
            conversation=self.conversation,
            catalog_version=1,
        )

        self.assertEqual(len(history), 10)
        self.assertTrue(all(message.result_preview is None for message in history))

    def test_get_history_limits_previews_to_most_recent_results(self):
        for index in range(5):
            self.create_completed_exchange(
                value=f"category_{index}",
            )

        history = self.service.get_history(
            conversation=self.conversation,
            catalog_version=1,
        )

        previews = [
            message.result_preview
            for message in history
            if message.result_preview is not None
        ]

        self.assertEqual(len(history), 10)
        self.assertEqual(
            len(previews),
            MAX_HISTORY_RESULT_PREVIEWS,
        )
        self.assertEqual(
            [preview["rows"][0][0] for preview in previews],
            ["category_2", "category_3", "category_4"],
        )

    def test_get_history_excludes_oversized_result_preview(self):
        self.create_completed_exchange(
            value="a" * MAX_PREVIEW_BYTES,
        )

        history = self.service.get_history(
            conversation=self.conversation,
            catalog_version=1,
        )

        self.assertEqual(len(history), 2)
        self.assertIsNone(history[1].result_preview)

    def test_get_history_excludes_current_and_later_messages(self):
        run = self.create_completed_exchange()

        current_message = self.service.add_message(
            conversation=self.conversation,
            role=Message.Role.USER,
            content="And what is its average review score?",
        )

        self.create_completed_exchange(
            value="another_category",
        )

        history = self.service.get_history(
            conversation=self.conversation,
            catalog_version=1,
            before_sequence_number=current_message.sequence_number,
        )

        self.assertEqual(len(history), 2)
        self.assertEqual(
            history[1].result_preview,
            run.result_preview,
        )

    def test_get_history_excludes_other_conversation_results(self):
        other_conversation = self.service.create_conversation(
            project=self.project,
        )

        self.create_completed_exchange(
            value="other_category",
            conversation=other_conversation,
        )

        run = self.create_completed_exchange(
            value="current_category",
        )

        history = self.service.get_history(
            conversation=self.conversation,
            catalog_version=1,
        )

        self.assertEqual(len(history), 2)
        self.assertEqual(
            history[1].result_preview,
            run.result_preview,
        )

    def test_get_history_excludes_other_project_results(self):
        other_project = create_test_project(
            name="Other project",
        )

        other_conversation = self.service.create_conversation(
            project=other_project,
        )

        self.create_completed_exchange(
            value="other_project_category",
            conversation=other_conversation,
        )

        run = self.create_completed_exchange(
            value="current_project_category",
        )

        history = self.service.get_history(
            conversation=self.conversation,
            catalog_version=1,
        )

        self.assertEqual(len(history), 2)
        self.assertEqual(
            history[1].result_preview,
            run.result_preview,
        )
