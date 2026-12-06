import asyncio
import logging
import time
from collections.abc import Collection
from dataclasses import replace
from uuid import UUID, uuid4

from smeshariki_ai.agent import (
    AgentResponse,
    AgentTextDelta,
    Message,
    MessageRole,
    UserRequest,
)
from smeshariki_ai.agent.models import StoryIntent
from smeshariki_ai.application.errors import (
    AgentServiceUnavailableError,
    DialogEventStoreUnavailableError,
)
from smeshariki_ai.application.event_broker import DialogEventBroker
from smeshariki_ai.application.events import (
    DialogEvent,
    DialogEventType,
    DialogSubscription,
)
from smeshariki_ai.application.story_generation import AgentRunner, StoryGeneration
from smeshariki_ai.dialogs import (
    REPORT_NEWS_LIMIT,
    DialogNotFoundError,
    DialogRun,
    DialogStoreUnavailableError,
    DialogSummary,
    DialogTranscript,
    HistoryStore,
    ReportNews,
    ReportReason,
    RunStatus,
)
from smeshariki_ai.dialogs.models import ACTIVE_RUN_STATUSES
from smeshariki_ai.observability import bind_context, log_event, utc_now
from smeshariki_ai.stories.models import (
    ClarificationDraft,
    StoryDraft,
    StoryNotFoundError,
)
from smeshariki_ai.stories.store import StoryStore

logger = logging.getLogger(__name__)

DIALOG_LIST_LIMIT = 50


class AgentService:
    def __init__(
        self,
        agent: AgentRunner,
        history_store: HistoryStore,
        event_broker: DialogEventBroker,
        stories: StoryStore | None = None,
    ) -> None:
        self._agent = agent
        self._stories = stories
        self._story_generation = (
            StoryGeneration(agent, stories) if stories is not None else None
        )
        self._history_store = history_store
        self._event_broker = event_broker
        self._state_lock = asyncio.Lock()
        self._accepting = True
        self._dialog_tails: dict[UUID, asyncio.Task[None]] = {}
        self._tasks: dict[tuple[UUID, UUID], asyncio.Task[None]] = {}

    async def startup(self) -> None:
        await self._history_store.interrupt_runs()

    async def start_dialog(self, user_id: UUID) -> UUID:
        async with self._state_lock:
            self._ensure_accepting()
            dialog_id = await self._history_store.create(user_id)

        log_event(logger, logging.INFO, "dialog.created", dialog_id=str(dialog_id))
        return dialog_id

    async def list_dialogs(self, user_id: UUID) -> tuple[DialogSummary, ...]:
        return await self._history_store.list_dialogs(user_id, limit=DIALOG_LIST_LIMIT)

    async def transcript(self, user_id: UUID, dialog_id: UUID) -> DialogTranscript:
        transcript = await self._history_store.transcript(user_id, dialog_id)
        if self._stories is None:
            return transcript
        details = await self._stories.details(user_id, dialog_id)
        return replace(
            transcript,
            messages=tuple(
                replace(message, turn=details.get(message.id))
                for message in transcript.messages
            ),
        )

    async def delete_dialog(self, user_id: UUID, dialog_id: UUID) -> None:
        await self._history_store.delete(user_id, dialog_id)
        log_event(logger, logging.INFO, "dialog.deleted", dialog_id=str(dialog_id))

    async def set_feedback(
        self,
        user_id: UUID,
        dialog_id: UUID,
        message_id: int,
        score: int,
    ) -> None:
        await self._history_store.set_feedback(user_id, dialog_id, message_id, score)
        log_event(
            logger,
            logging.INFO,
            "dialog.feedback.set",
            dialog_id=str(dialog_id),
            message_id=message_id,
            score=score,
        )

    async def clear_feedback(
        self, user_id: UUID, dialog_id: UUID, message_id: int
    ) -> None:
        await self._history_store.clear_feedback(user_id, dialog_id, message_id)
        log_event(
            logger,
            logging.INFO,
            "dialog.feedback.cleared",
            dialog_id=str(dialog_id),
            message_id=message_id,
        )

    async def report(
        self,
        user_id: UUID,
        dialog_id: UUID,
        message_id: int,
        reason: ReportReason,
        comment: str | None,
    ) -> int:
        report_id = await self._history_store.report(
            user_id, dialog_id, message_id, reason, comment
        )
        log_event(
            logger,
            logging.INFO,
            "dialog.report.created",
            dialog_id=str(dialog_id),
            message_id=message_id,
            report_id=report_id,
            reason=reason.value,
        )
        return report_id

    async def report_news(self, user_id: UUID) -> tuple[ReportNews, ...]:
        return await self._history_store.report_news(user_id, limit=REPORT_NEWS_LIMIT)

    async def mark_report_news_seen(
        self, user_id: UUID, report_ids: Collection[int]
    ) -> None:
        count = await self._history_store.mark_report_news_seen(user_id, report_ids)
        log_event(logger, logging.INFO, "dialog.report.news_seen", count=count)

    async def submit(
        self,
        user_id: UUID,
        dialog_id: UUID,
        request: UserRequest,
        *,
        run_id: UUID | None = None,
    ) -> UUID:
        if request.reply_to_version_id is not None:
            if self._stories is None:
                raise StoryNotFoundError
            await self._stories.dialog_version(
                user_id, dialog_id, request.reply_to_version_id
            )
        return await self._enqueue(user_id, dialog_id, request, run_id=run_id)

    async def choose_story(
        self, user_id: UUID, dialog_id: UUID, clarification_id: int, version_id: UUID
    ) -> UUID | None:
        if self._stories is None:
            raise StoryNotFoundError
        pending = await self._stories.pending(
            user_id, dialog_id, clarification_id, version_id
        )
        if pending is None:
            return None
        return await self._enqueue(
            user_id,
            dialog_id,
            UserRequest(
                content=pending.request,
                reading_minutes=pending.reading_minutes,
                reply_to_version_id=version_id,
            ),
            resolves=clarification_id,
        )

    async def _enqueue(
        self,
        user_id: UUID,
        dialog_id: UUID,
        request: UserRequest,
        *,
        run_id: UUID | None = None,
        resolves: int | None = None,
    ) -> UUID:
        run_id = run_id or uuid4()
        async with self._state_lock:
            self._ensure_accepting()
            if not await self._history_store.create_run(user_id, dialog_id, run_id):
                return run_id
            previous_task = self._dialog_tails.get(dialog_id)
            with bind_context(dialog_id=str(dialog_id)):
                task = asyncio.create_task(
                    self._run_after(
                        previous_task,
                        user_id,
                        dialog_id,
                        run_id,
                        request,
                        resolves=resolves,
                    ),
                    name=f"agent-dialog-{dialog_id}",
                )
            self._dialog_tails[dialog_id] = task
            self._tasks[(dialog_id, run_id)] = task
            task.add_done_callback(
                lambda completed: self._task_done(dialog_id, run_id, completed)
            )

        log_event(
            logger, logging.INFO, "dialog.request.accepted", dialog_id=str(dialog_id)
        )
        return run_id

    async def run_status(
        self, user_id: UUID, dialog_id: UUID, run_id: UUID
    ) -> DialogRun:
        async with self._state_lock:
            run = await self._history_store.get_run(user_id, dialog_id, run_id)
            if (
                run.status not in ACTIVE_RUN_STATUSES
                or (dialog_id, run_id) in self._tasks
            ):
                return run
            # A task may have ended while its final DB update was unavailable.
            await self._history_store.update_run(
                dialog_id, run_id, RunStatus.INTERRUPTED
            )
            return await self._history_store.get_run(user_id, dialog_id, run_id)

    async def subscribe(
        self, user_id: UUID, dialog_id: UUID, *, last_event_id: str | None = None
    ) -> DialogSubscription:
        await self._history_store.get(user_id, dialog_id)
        async with self._state_lock:
            self._ensure_accepting()
            subscription = await self._event_broker.subscribe(
                dialog_id, last_event_id=last_event_id
            )
        log_event(
            logger, logging.INFO, "dialog.subscription.opened", dialog_id=str(dialog_id)
        )
        return subscription

    async def unsubscribe(self, subscription: DialogSubscription) -> None:
        await self._event_broker.unsubscribe(subscription)
        log_event(
            logger,
            logging.INFO,
            "dialog.subscription.closed",
            dialog_id=str(subscription.dialog_id),
        )

    async def shutdown(self) -> None:
        async with self._state_lock:
            self._accepting = False
            tasks = tuple(self._tasks.values())
            for task in tasks:
                task.cancel()

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        self._tasks.clear()
        self._dialog_tails.clear()
        try:
            if tasks:
                await self._history_store.interrupt_runs()
        finally:
            await self._event_broker.shutdown()

    async def _run_after(
        self,
        previous_task: asyncio.Task[None] | None,
        user_id: UUID,
        dialog_id: UUID,
        run_id: UUID,
        request: UserRequest,
        *,
        resolves: int | None = None,
    ) -> None:
        started_at = utc_now()
        started = time.monotonic()
        try:
            if previous_task is not None:
                await previous_task

            if resolves is not None:
                assert (
                    self._stories is not None
                    and request.reply_to_version_id is not None
                )
                if (
                    await self._stories.pending(
                        user_id, dialog_id, resolves, request.reply_to_version_id
                    )
                    is None
                ):
                    await self._history_store.update_run(
                        dialog_id, run_id, RunStatus.INTERRUPTED
                    )
                    return

            if not await self._history_store.update_run(
                dialog_id, run_id, RunStatus.RUNNING
            ):
                raise DialogNotFoundError(dialog_id)
            log_event(
                logger, logging.INFO, "dialog.run.started", dialog_id=str(dialog_id)
            )
            streaming = await self._publish(
                dialog_id,
                DialogEvent(type=DialogEventType.MESSAGE_START, run_id=run_id),
            )
            history = await self._history_store.get(user_id, dialog_id)
            delta_index = 0
            generation = self._story_generation
            if generation is not None:
                request = await generation.context(user_id, dialog_id, request)

            result: (
                AgentResponse
                | StoryIntent
                | StoryDraft
                | ClarificationDraft
                | str
                | None
            ) = None
            if resolves is not None:
                assert generation is not None and request.story_context is not None
                result = await generation.generate(
                    history,
                    request,
                    base=request.story_context,
                    title=request.story_context.title,
                )
            else:
                async for event in self._agent.run(history, request):
                    if isinstance(event, AgentTextDelta):
                        if streaming:
                            delta_index += 1
                            streaming = await self._publish(
                                dialog_id,
                                DialogEvent(
                                    type=DialogEventType.MESSAGE_DELTA,
                                    run_id=run_id,
                                    delta_index=delta_index,
                                    delta=event.content,
                                ),
                            )
                    else:
                        result = event
                if isinstance(result, StoryIntent):
                    assert generation is not None
                    result = await generation.interpret(
                        user_id, dialog_id, history, request, result
                    )

            if result is None:
                raise RuntimeError("Agent stream ended without a response.")
            turn = None
            if (
                isinstance(result, (StoryDraft, ClarificationDraft))
                or resolves is not None
            ):
                assert self._stories is not None
                reply = (
                    result.question
                    if isinstance(result, ClarificationDraft)
                    else "Сказка готова."
                )
                saved = await self._stories.save_turn(
                    user_id,
                    dialog_id,
                    request.content,
                    reply,
                    reading_minutes=request.reading_minutes,
                    draft=result if isinstance(result, StoryDraft) else None,
                    clarification=result
                    if isinstance(result, ClarificationDraft)
                    else None,
                    resolves=resolves,
                    run_id=run_id,
                )
                if saved is None:
                    await self._history_store.update_run(
                        dialog_id, run_id, RunStatus.INTERRUPTED
                    )
                    return
                message_id, turn = saved
            else:
                reply = result.content if isinstance(result, AgentResponse) else result
                if isinstance(result, str) and streaming:
                    delta_index += 1
                    await self._publish(
                        dialog_id,
                        DialogEvent(
                            type=DialogEventType.MESSAGE_DELTA,
                            delta=result,
                            run_id=run_id,
                            delta_index=delta_index,
                        ),
                    )
                message_ids = await self._history_store.append(
                    dialog_id,
                    (
                        Message(role=MessageRole.USER, content=request.content),
                        Message(role=MessageRole.ASSISTANT, content=reply),
                    ),
                    run_id=run_id,
                )
                message_id = message_ids[-1]
            log_event(
                logger,
                logging.INFO,
                "dialog.history.persisted",
                dialog_id=str(dialog_id),
            )
            await self._publish(
                dialog_id,
                DialogEvent(
                    type=DialogEventType.MESSAGE_END,
                    run_id=run_id,
                    message_id=message_id,
                    message=reply if turn is not None else None,
                    turn=turn,
                ),
            )
            log_event(
                logger,
                logging.INFO,
                "dialog.run.completed",
                dialog_id=str(dialog_id),
                started_at=started_at,
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                outcome="completed",
            )
        except asyncio.CancelledError:
            if await self._fail_run(dialog_id, run_id, RunStatus.INTERRUPTED):
                await self._publish_error(dialog_id, run_id)
            log_event(
                logger,
                logging.INFO,
                "dialog.run.cancelled",
                dialog_id=str(dialog_id),
                started_at=started_at,
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                outcome="cancelled",
            )
            raise
        except Exception as error:
            changed = await self._fail_run(dialog_id, run_id, RunStatus.FAILED)
            if changed or isinstance(error, DialogNotFoundError):
                await self._publish_error(dialog_id, run_id)
            log_event(
                logger,
                logging.ERROR,
                "dialog.run.failed",
                dialog_id=str(dialog_id),
                error_type=type(error).__name__,
                started_at=started_at,
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                outcome="failed",
            )

    async def _fail_run(self, dialog_id: UUID, run_id: UUID, status: RunStatus) -> bool:
        try:
            return await self._history_store.update_run(dialog_id, run_id, status)
        except DialogStoreUnavailableError:
            log_event(
                logger,
                logging.WARNING,
                "dialog.run.status_unavailable",
                dialog_id=str(dialog_id),
            )
            return False

    async def _publish(self, dialog_id: UUID, event: DialogEvent) -> bool:
        try:
            await self._event_broker.publish(dialog_id, event)
        except DialogEventStoreUnavailableError:
            log_event(
                logger,
                logging.WARNING,
                "dialog.stream.publish_failed",
                dialog_id=str(dialog_id),
            )
            return False
        return True

    async def _publish_error(self, dialog_id: UUID, run_id: UUID) -> None:
        await self._publish(
            dialog_id,
            DialogEvent(
                type=DialogEventType.MESSAGE_ERROR,
                run_id=run_id,
                code="agent_error",
                message="Agent request failed.",
            ),
        )

    def _task_done(
        self, dialog_id: UUID, run_id: UUID, task: asyncio.Task[None]
    ) -> None:
        self._tasks.pop((dialog_id, run_id), None)
        if self._dialog_tails.get(dialog_id) is task:
            self._dialog_tails.pop(dialog_id, None)

        try:
            task.exception()
        except asyncio.CancelledError:
            pass

    def _ensure_accepting(self) -> None:
        if not self._accepting:
            raise AgentServiceUnavailableError(
                "The agent service is not accepting new requests."
            )
