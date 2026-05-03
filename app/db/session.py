from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy import text

from app.db.models import Base


def create_engine(database_url: str) -> AsyncEngine:
    kwargs: dict[str, object] = {"echo": False}

    if database_url.startswith("sqlite+aiosqlite"):
        kwargs["connect_args"] = {"timeout": 30}

    if database_url.endswith(":memory:"):
        kwargs["poolclass"] = StaticPool

    return create_async_engine(database_url, **kwargs)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
        class_=AsyncSession,
    )


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        if connection.dialect.name == "sqlite":
            await _migrate_sqlite_schema(connection)


async def _migrate_sqlite_schema(connection) -> None:
    result = await connection.execute(text("PRAGMA table_info(users)"))
    user_columns = {row[1] for row in result.fetchall()}

    if "ati_login" not in user_columns:
        await connection.execute(text("ALTER TABLE users ADD COLUMN ati_login VARCHAR(255)"))

    if "ati_password_encrypted" not in user_columns:
        await connection.execute(
            text("ALTER TABLE users ADD COLUMN ati_password_encrypted VARCHAR(2048)")
        )

    if "ati_login_updated_at" not in user_columns:
        await connection.execute(
            text("ALTER TABLE users ADD COLUMN ati_login_updated_at DATETIME")
        )

    result = await connection.execute(text("PRAGMA table_info(filters)"))
    existing_columns = {row[1] for row in result.fetchall()}

    if "loading_date" not in existing_columns:
        await connection.execute(
            text("ALTER TABLE filters ADD COLUMN loading_date VARCHAR(255)")
        )

    if "loading_type" not in existing_columns:
        await connection.execute(
            text("ALTER TABLE filters ADD COLUMN loading_type VARCHAR(255)")
        )
