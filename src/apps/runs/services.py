import logging
import time

from django.utils import timezone

from apps.conversations.models import Conversation, Message
from apps.projects.models import Project
from apps.runs.error_messages import get_safe_conversation_error_message
from apps.runs.exceptions import ProjectNotReadyError
from apps.runs.models import QuestionRun
from apps.runs.tracer import DjangoQueryTracer
from config.observability import (
    record_llm_token_metrics,
    record_question_run_metrics,
    traced_question_run,
)
from query_engine.exceptions import (
    SQLGenerationError,
    SQLValidationError,
)
from query_engine.orchestrator import QueryOrchestrator
from query_engine.result_serializer import serialize_result_preview
from query_engine.types import (
    CannotAnswerResult,
    ClarificationResult,
    QueryRunResult,
)

logger = logging.getLogger(__name__)


class QuestionRunService:
    def __init__(
        self,
        generator,
        validator,
        executor_factory,
        result_validator,
        answer_generator,
        catalog_reader,
        conversation_service,
    ) -> None:
        self._generator = generator
        self._validator = validator
        self._executor_factory = executor_factory
        self._result_validator = result_validator
        self._answer_generator = answer_generator
        self._catalog_reader = catalog_reader
        self._conversation_service = conversation_service

    def run(
        self,
        project: Project,
        conversation: Conversation,
        question: str,
    ) -> QueryRunResult | ClarificationResult | CannotAnswerResult:
        if project.status != Project.Status.READY:
            raise ProjectNotReadyError("Project is not ready.")

        if conversation.project_id != project.id:
            raise ValueError("Conversation does not belong to project.")

        user_message = self._conversation_service.add_message(
            conversation=conversation,
            role=Message.Role.USER,
            content=question,
        )

        self._conversation_service.set_title_from_question(
            conversation=conversation,
            question=question,
        )

        started_perf_counter = time.perf_counter()
        question_run = QuestionRun.objects.create(
            project=project,
            conversation=conversation,
            user_message=user_message,
            status=QuestionRun.Status.RUNNING,
            started_at=timezone.now(),
        )

        with traced_question_run(
            project_id=project.id,
            question_run_id=question_run.id,
        ):
            return self._execute_run(
                project=project,
                conversation=conversation,
                question=question,
                question_run=question_run,
                started_perf_counter=started_perf_counter,
            )

    def _execute_run(
        self,
        project: Project,
        conversation: Conversation,
        question: str,
        question_run: QuestionRun,
        started_perf_counter: float,
    ) -> QueryRunResult | ClarificationResult | CannotAnswerResult:
        try:
            catalog = self._catalog_reader.get_current(
                project=project,
            )
            history = self._conversation_service.get_history(
                conversation=conversation,
                catalog_version=catalog.version,
                before_sequence_number=(question_run.user_message.sequence_number),
            )

            config = project.data_source.to_connection_config()
            executor = self._executor_factory(config)

            tracer = DjangoQueryTracer(
                question_run=question_run,
            )

            orchestrator = QueryOrchestrator(
                generator=self._generator,
                validator=self._validator,
                executor=executor,
                result_validator=self._result_validator,
                answer_generator=self._answer_generator,
                tracer=tracer,
            )

            result = orchestrator.run(
                question=question,
                catalog=catalog,
                history=history,
            )

            if isinstance(result, ClarificationResult):
                assistant_message = self._conversation_service.add_message(
                    conversation=conversation,
                    role=Message.Role.ASSISTANT,
                    content=result.question,
                )

                question_run.assistant_message = assistant_message
                question_run.status = QuestionRun.Status.NEEDS_CLARIFICATION
                self._apply_llm_usage(question_run, result.usages)
                self._complete_run_timing(
                    question_run,
                    started_perf_counter=started_perf_counter,
                )

                question_run.save(
                    update_fields=[
                        "assistant_message",
                        "status",
                        "completed_at",
                        "latency_ms",
                        "model_name",
                        "prompt_tokens",
                        "completion_tokens",
                    ]
                )

                return result

            if isinstance(result, CannotAnswerResult):
                assistant_message = self._conversation_service.add_message(
                    conversation=conversation,
                    role=Message.Role.ASSISTANT,
                    content=result.message,
                )

                question_run.assistant_message = assistant_message
                question_run.status = QuestionRun.Status.REJECTED
                self._apply_llm_usage(question_run, result.usages)
                self._complete_run_timing(
                    question_run,
                    started_perf_counter=started_perf_counter,
                )

                question_run.save(
                    update_fields=[
                        "assistant_message",
                        "status",
                        "completed_at",
                        "latency_ms",
                        "model_name",
                        "prompt_tokens",
                        "completion_tokens",
                    ]
                )

                return result

        except SQLValidationError as exc:
            assistant_message = self._conversation_service.add_message(
                conversation=conversation,
                role=Message.Role.ASSISTANT,
                content=(
                    "I can't answer this question with the data available "
                    "in this project."
                ),
            )

            question_run.assistant_message = assistant_message
            question_run.status = QuestionRun.Status.FAILED
            self._complete_run_timing(
                question_run,
                started_perf_counter=started_perf_counter,
            )
            question_run.error_code = exc.__class__.__name__
            question_run.error_message = str(exc)
            question_run.save(
                update_fields=[
                    "assistant_message",
                    "status",
                    "completed_at",
                    "latency_ms",
                    "error_code",
                    "error_message",
                ]
            )

            raise

        except Exception as exc:
            safe_message = get_safe_conversation_error_message(exc)

            assistant_message = self._conversation_service.add_message(
                conversation=conversation,
                role=Message.Role.ASSISTANT,
                content=safe_message,
            )

            question_run.assistant_message = assistant_message
            question_run.status = QuestionRun.Status.FAILED
            self._complete_run_timing(
                question_run,
                started_perf_counter=started_perf_counter,
            )
            question_run.error_code = exc.__class__.__name__
            question_run.error_message = str(exc)

            question_run.save(
                update_fields=[
                    "assistant_message",
                    "status",
                    "completed_at",
                    "latency_ms",
                    "error_code",
                    "error_message",
                ]
            )

            log_extra = {
                "event": "question_run.failed",
                "project_id": project.id,
                "question_run_id": question_run.id,
            }

            if isinstance(exc, SQLGenerationError):
                log_extra["error_reason"] = exc.reason.value

            logger.exception(
                "Unexpected failure while processing question run.",
                extra=log_extra,
            )
            raise

        assistant_message = self._conversation_service.add_message(
            conversation=conversation,
            role=Message.Role.ASSISTANT,
            content=result.answer,
        )

        question_run.assistant_message = assistant_message
        question_run.status = QuestionRun.Status.COMPLETED
        self._apply_llm_usage(question_run, result.usages)
        self._complete_run_timing(
            question_run,
            started_perf_counter=started_perf_counter,
        )
        question_run.row_count = len(result.execution.rows)
        question_run.catalog_version = catalog.version
        question_run.result_preview = serialize_result_preview(
            result.execution,
        )
        question_run.save(
            update_fields=[
                "assistant_message",
                "status",
                "completed_at",
                "latency_ms",
                "row_count",
                "catalog_version",
                "result_preview",
                "model_name",
                "prompt_tokens",
                "completion_tokens",
            ]
        )

        return result

    @staticmethod
    def _complete_run_timing(
        question_run: QuestionRun,
        started_perf_counter: float,
    ) -> None:
        question_run.completed_at = timezone.now()
        question_run.latency_ms = max(
            0,
            int((time.perf_counter() - started_perf_counter) * 1000),
        )

        record_question_run_metrics(
            status=question_run.status,
            duration_ms=question_run.latency_ms,
        )

    @staticmethod
    def _apply_llm_usage(question_run: QuestionRun, usages) -> None:
        if not usages:
            return

        for usage in usages:
            record_llm_token_metrics(
                model=usage.model,
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
            )

        question_run.model_name = usages[0].model

        prompt_tokens = [usage.prompt_tokens for usage in usages]
        completion_tokens = [usage.completion_tokens for usage in usages]

        if all(value is not None for value in prompt_tokens):
            question_run.prompt_tokens = sum(prompt_tokens)

        if all(value is not None for value in completion_tokens):
            question_run.completion_tokens = sum(completion_tokens)
