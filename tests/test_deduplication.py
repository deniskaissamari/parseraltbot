import pytest

from app.db.repository import Repository
from app.db.session import create_engine, create_session_factory, init_db
from app.services.deduplication_service import DeduplicationService


@pytest.mark.asyncio
async def test_duplicate_request_not_sent_twice(tmp_path) -> None:
    db_path = tmp_path / "test.db"
    engine = create_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    session_factory = create_session_factory(engine)
    await init_db(engine)

    async with session_factory() as session:
        repository = Repository(session)
        user = await repository.get_or_create_user(telegram_user_id=1001)
        deduplication = DeduplicationService(repository)

        assert await deduplication.was_already_sent(user.id, "ati-1") is False
        assert await deduplication.mark_as_sent(user.id, "ati-1") is True
        assert await deduplication.was_already_sent(user.id, "ati-1") is True
        assert await deduplication.mark_as_sent(user.id, "ati-1") is False

    await engine.dispose()

