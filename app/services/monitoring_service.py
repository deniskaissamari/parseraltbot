import asyncio
import logging
from dataclasses import dataclass

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ati.browser_client import AtiBrowserClientError
from app.ati.client import AtiClientProtocol
from app.db.repository import Repository
from app.services.deduplication_service import DeduplicationService
from app.services.filter_service import request_matches_filters
from app.services.notification_service import NotificationService

logger = logging.getLogger(__name__)


@dataclass
class MonitoringResult:
    user_id: int | None = None
    found_items: int = 0
    sent_items: int = 0
    skipped_duplicates: int = 0
    errors: int = 0
    error_message: str | None = None


class MonitoringService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        ati_client: AtiClientProtocol,
        notification_service: NotificationService,
        poll_interval_seconds: int,
    ) -> None:
        self.session_factory = session_factory
        self.ati_client = ati_client
        self.notification_service = notification_service
        self.poll_interval_seconds = poll_interval_seconds
        self._task: asyncio.Task[None] | None = None
        self._check_lock = asyncio.Lock()
        self._single_check_timeout_seconds = 180

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return

        logger.info(
            "Starting MonitoringService, poll_interval_seconds=%s",
            self.poll_interval_seconds,
        )
        self._task = asyncio.create_task(
            self._run_forever(),
            name="ati-monitoring-service",
        )

    async def stop(self) -> None:
        if self._task is None or self._task.done():
            return

        logger.info("Stopping MonitoringService")
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            logger.info("MonitoringService stopped")

    async def check_all_users(self) -> MonitoringResult:
        try:
            async with self.session_factory() as session:
                repository = Repository(session)
                users = await repository.get_active_users()
        except SQLAlchemyError:
            logger.exception("Database error while loading active users")
            return MonitoringResult(errors=1)

        logger.info("Active monitoring users: %s", len(users))

        total = MonitoringResult()
        for user in users:
            result = await self.check_user(user.id)
            total.found_items += result.found_items
            total.sent_items += result.sent_items
            total.skipped_duplicates += result.skipped_duplicates
            total.errors += result.errors

        logger.info(
            "Monitoring check completed: found=%s, sent=%s, duplicates=%s, errors=%s",
            total.found_items,
            total.sent_items,
            total.skipped_duplicates,
            total.errors,
        )
        return total

    async def check_user(self, user_id: int) -> MonitoringResult:
        return await self._check_user_by_id(
            user_id=user_id,
            require_monitoring_enabled=True,
        )

    async def check_now_for_telegram_user(
        self,
        telegram_user_id: int,
    ) -> MonitoringResult:
        try:
            async with self.session_factory() as session:
                repository = Repository(session)
                user = await repository.get_or_create_user(telegram_user_id)
                user_id = user.id
        except SQLAlchemyError:
            logger.exception(
                "Database error while preparing manual check for telegram_user_id=%s",
                telegram_user_id,
            )
            return MonitoringResult(errors=1)

        return await self._check_user_by_id(
            user_id=user_id,
            require_monitoring_enabled=False,
        )

    async def validate_ati_login(
        self,
        telegram_user_id: int,
        confirmation_code: str | None = None,
    ) -> None:
        check_login = getattr(self.ati_client, "check_login", None)
        if check_login is None:
            return

        async with self.session_factory() as session:
            repository = Repository(session)
            user = await repository.get_or_create_user(telegram_user_id)
            await check_login(user, confirmation_code=confirmation_code)

    async def _run_forever(self) -> None:
        while True:
            try:
                await self.check_all_users()
            except Exception:
                logger.exception("Unexpected error in monitoring loop")

            await asyncio.sleep(self.poll_interval_seconds)

    async def _check_user_by_id(
        self,
        *,
        user_id: int,
        require_monitoring_enabled: bool,
    ) -> MonitoringResult:
        if self._check_lock.locked():
            logger.info("ATI check skipped because another check is already running")
            return MonitoringResult(
                user_id=user_id,
                errors=1,
                error_message=(
                    "Проверка ATI.SU уже выполняется. Подождите окончания текущей "
                    "проверки и нажмите «Проверить сейчас» еще раз."
                ),
            )

        async with self._check_lock:
            try:
                return await asyncio.wait_for(
                    self._check_user_by_id_locked(
                        user_id=user_id,
                        require_monitoring_enabled=require_monitoring_enabled,
                    ),
                    timeout=self._single_check_timeout_seconds,
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "ATI check timed out for user_id=%s after %s seconds",
                    user_id,
                    self._single_check_timeout_seconds,
                )
                return MonitoringResult(
                    user_id=user_id,
                    errors=1,
                    error_message=(
                        "Проверка ATI.SU заняла слишком много времени. "
                        "Попробуйте еще раз или временно упростите фильтры."
                    ),
                )

    async def _check_user_by_id_locked(
        self,
        *,
        user_id: int,
        require_monitoring_enabled: bool,
    ) -> MonitoringResult:
        result = MonitoringResult(user_id=user_id)

        try:
            async with self.session_factory() as session:
                repository = Repository(session)
                user = await repository.get_user_by_id(user_id)
                if user is None:
                    logger.warning("User id=%s not found", user_id)
                    return result

                if require_monitoring_enabled and not user.monitoring_enabled:
                    logger.info("Monitoring disabled for user_id=%s", user_id)
                    return result

                filters = await repository.get_filters_for_user(user.id)

                try:
                    requests = await self.ati_client.get_requests_by_filters(
                        filters,
                        user=user,
                    )
                except AtiBrowserClientError as error:
                    logger.warning(
                        "ATI browser client error for user_id=%s: %s",
                        user.id,
                        error,
                    )
                    result.errors += 1
                    result.error_message = str(error)
                    return result
                except Exception:
                    logger.exception("Failed to get requests for user_id=%s", user.id)
                    result.errors += 1
                    result.error_message = "Не удалось получить заявки с ATI.SU."
                    return result

                result.found_items = len(requests)
                logger.info(
                    "Found %s requests for user_id=%s",
                    result.found_items,
                    user.id,
                )

                deduplication = DeduplicationService(repository)

                for request_item in requests:
                    # Дополнительная локальная проверка защищает от ошибок внешнего источника.
                    if not request_matches_filters(request_item, filters):
                        continue

                    if await deduplication.was_already_sent(
                        user.id,
                        request_item.external_id,
                    ):
                        result.skipped_duplicates += 1
                        continue

                    notification_sent = await self.notification_service.send_new_request(
                        user.telegram_user_id,
                        request_item,
                    )
                    if not notification_sent:
                        result.errors += 1
                        continue

                    marked = await deduplication.mark_as_sent(
                        user.id,
                        request_item.external_id,
                    )
                    if marked:
                        result.sent_items += 1
                    else:
                        result.skipped_duplicates += 1

        except SQLAlchemyError:
            logger.exception("Database error while checking user_id=%s", user_id)
            result.errors += 1

        return result
