import json

from django.db.models import Max, Q

from apps.conversations.models import Conversation, Message
from apps.runs.models import QuestionRun
from query_engine.result_serializer import MAX_PREVIEW_BYTES
from query_engine.types import ConversationMessage

MAX_HISTORY_RESULT_PREVIEWS = 3
MAX_HISTORY_RESULT_BYTES = MAX_HISTORY_RESULT_PREVIEWS * MAX_PREVIEW_BYTES


class ConversationService:
    def add_message(
        self,
        conversation: Conversation,
        role: str,
        content: str,
    ) -> Message:
        max_sequence = conversation.messages.aggregate(
            max_sequence=Max("sequence_number")
        )["max_sequence"]

        next_sequence = (max_sequence or 0) + 1

        message = Message.objects.create(
            conversation=conversation,
            role=role,
            content=content,
            sequence_number=next_sequence,
        )

        conversation.save(
            update_fields=["updated_at"],
        )

        return message

    def get_history(
        self,
        conversation: Conversation,
        max_messages: int = 20,
        *,
        catalog_version: int | None = None,
        before_sequence_number: int | None = None,
    ) -> tuple[ConversationMessage, ...]:
        queryset = conversation.messages.exclude(
            Q(question_run__status=QuestionRun.Status.FAILED)
            | Q(generated_by_run__status=QuestionRun.Status.FAILED)
        )

        if before_sequence_number is not None:
            queryset = queryset.filter(
                sequence_number__lt=before_sequence_number,
            )

        messages = list(
            queryset.select_related("generated_by_run").order_by("-sequence_number")[
                :max_messages
            ]
        )

        history: list[ConversationMessage] = []
        preview_count = 0
        preview_bytes = 0

        for message in messages:
            result_preview = None

            if (
                catalog_version is not None
                and message.role == Message.Role.ASSISTANT
                and preview_count < MAX_HISTORY_RESULT_PREVIEWS
            ):
                run = getattr(message, "generated_by_run", None)

                if (
                    run is not None
                    and run.status == QuestionRun.Status.COMPLETED
                    and run.project_id == conversation.project_id
                    and run.conversation_id == conversation.id
                    and run.catalog_version == catalog_version
                    and run.result_preview is not None
                ):
                    encoded = json.dumps(
                        run.result_preview,
                        ensure_ascii=False,
                        allow_nan=False,
                        separators=(",", ":"),
                    ).encode("utf-8")

                    size = len(encoded)

                    if (
                        size <= MAX_PREVIEW_BYTES
                        and preview_bytes + size <= MAX_HISTORY_RESULT_BYTES
                    ):
                        result_preview = run.result_preview
                        preview_count += 1
                        preview_bytes += size

            history.append(
                ConversationMessage(
                    role=message.role,
                    content=message.content,
                    result_preview=result_preview,
                )
            )

        history.reverse()

        return tuple(history)

    def create_conversation(
        self,
        project,
        title: str = "",
    ) -> Conversation:
        return Conversation.objects.create(
            project=project,
            title=title,
        )

    def list_conversations(
        self,
        project,
    ):
        return Conversation.objects.filter(
            project=project,
        ).order_by("-updated_at")

    def get_conversation(
        self,
        project,
        conversation_id,
    ) -> Conversation:
        return Conversation.objects.get(
            id=conversation_id,
            project=project,
        )

    def set_title_from_question(
        self,
        conversation: Conversation,
        question: str,
        max_length: int = 80,
    ) -> None:
        if conversation.title:
            return

        title = question.strip()

        if len(title) > max_length:
            title = f"{title[: max_length - 1].rstrip()}…"

        conversation.title = title
        conversation.save(
            update_fields=[
                "title",
                "updated_at",
            ]
        )

    def rename_conversation(
        self,
        conversation: Conversation,
        title: str,
    ) -> Conversation:
        conversation.title = title.strip()
        conversation.save(
            update_fields=[
                "title",
                "updated_at",
            ]
        )
        return conversation
