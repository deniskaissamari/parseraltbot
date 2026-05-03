import pytest

from app.ati.client import MockAtiClient
from app.ati.schemas import RequestItem
from app.db.repository import Repository
from app.db.session import create_engine, create_session_factory, init_db
from app.services.monitoring_service import MonitoringService


class FakeNotificationService:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    async def send_new_request(self, telegram_user_id: int, item: RequestItem) -> bool:
        self.sent.append((telegram_user_id, item.external_id))
        return True


async def _build_service(tmp_path, requests: list[RequestItem]):
    db_path = tmp_path / "test.db"
    engine = create_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    session_factory = create_session_factory(engine)
    await init_db(engine)

    notifications = FakeNotificationService()
    service = MonitoringService(
        session_factory=session_factory,
        ati_client=MockAtiClient(requests=requests),
        notification_service=notifications,
        poll_interval_seconds=1,
    )
    return engine, session_factory, service, notifications


@pytest.mark.asyncio
async def test_new_request_sent_once(tmp_path) -> None:
    item = RequestItem(
        external_id="ati-1",
        from_city="Санкт-Петербург",
        to_city="Москва",
        cargo_name="оборудование",
    )
    engine, session_factory, service, notifications = await _build_service(
        tmp_path,
        [item],
    )

    async with session_factory() as session:
        repository = Repository(session)
        await repository.set_monitoring_enabled(telegram_user_id=1001, enabled=True)

    first_result = await service.check_all_users()
    second_result = await service.check_all_users()

    assert first_result.sent_items == 1
    assert second_result.sent_items == 0
    assert notifications.sent == [(1001, "ati-1")]

    await engine.dispose()


@pytest.mark.asyncio
async def test_disabled_monitoring_user_gets_no_notifications(tmp_path) -> None:
    item = RequestItem(
        external_id="ati-1",
        from_city="Санкт-Петербург",
        to_city="Москва",
    )
    engine, session_factory, service, notifications = await _build_service(
        tmp_path,
        [item],
    )

    async with session_factory() as session:
        repository = Repository(session)
        await repository.set_monitoring_enabled(telegram_user_id=1001, enabled=False)

    result = await service.check_all_users()

    assert result.sent_items == 0
    assert notifications.sent == []

    await engine.dispose()

