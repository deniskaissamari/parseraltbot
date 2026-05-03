import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher

from app.ati.browser_client import AtiBrowserClient, AtiBrowserSettings
from app.ati.client import MockAtiClient
from app.bot.handlers import setup_handlers
from app.config import get_settings
from app.db.session import create_engine, create_session_factory, init_db
from app.security import CredentialCipher
from app.services.monitoring_service import MonitoringService
from app.services.notification_service import NotificationService

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _validate_token(token: str) -> None:
    if not token or token == "put_your_telegram_bot_token_here":
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN is not configured. "
            "Create .env from .env.example and put your Telegram bot token there."
        )


def _build_browser_ati_client(
    settings,
    credential_cipher: CredentialCipher,
) -> AtiBrowserClient:
    return AtiBrowserClient(
        AtiBrowserSettings(
            login_url=settings.ati_login_url,
            loads_url=settings.ati_loads_url,
            state_dir=settings.ati_browser_state_dir,
            headless=settings.ati_browser_headless,
            timeout_seconds=settings.ati_browser_timeout_seconds,
        ),
        credential_cipher=credential_cipher,
    )


async def main() -> None:
    setup_logging()
    settings = get_settings()
    _validate_token(settings.telegram_bot_token)
    credential_cipher = CredentialCipher(
        settings.ati_credentials_secret or settings.telegram_bot_token
    )

    logger.info("Starting bot application")

    engine = create_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    await init_db(engine)
    logger.info("Database initialized")

    if settings.use_mock_ati_client:
        ati_client = MockAtiClient()
        logger.info("Using MockAtiClient")
    else:
        ati_client = _build_browser_ati_client(settings, credential_cipher)
        logger.info("Using AtiBrowserClient")

    bot = Bot(token=settings.telegram_bot_token)
    dispatcher = Dispatcher()

    notification_service = NotificationService(bot)
    monitoring_service = MonitoringService(
        session_factory=session_factory,
        ati_client=ati_client,
        notification_service=notification_service,
        poll_interval_seconds=settings.ati_poll_interval_seconds,
    )

    setup_handlers(
        dispatcher=dispatcher,
        session_factory=session_factory,
        monitoring_service=monitoring_service,
        credential_cipher=credential_cipher,
    )

    await monitoring_service.start()

    try:
        logger.info("Starting Telegram polling")
        await dispatcher.start_polling(
            bot,
            session_factory=session_factory,
            monitoring_service=monitoring_service,
            credential_cipher=credential_cipher,
        )
    finally:
        await monitoring_service.stop()
        await bot.session.close()
        await engine.dispose()
        logger.info("Bot application stopped")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except RuntimeError as error:
        print(f"Ошибка запуска: {error}", file=sys.stderr)
        raise SystemExit(1) from error
