import logging
from typing import Any

from aiogram import Bot

from app.ati.schemas import RequestItem

logger = logging.getLogger(__name__)


def _display(value: Any) -> str:
    if value is None or str(value).strip() == "":
        return "не указано"
    return str(value)


def format_request_item(item: RequestItem) -> str:
    return "\n".join(
        [
            "🚚 Новая заявка",
            "",
            f"📍 Откуда: {_display(item.from_city)}",
            f"🏁 Куда: {_display(item.to_city)}",
            f"📦 Груз: {_display(item.cargo_name)}",
            f"↕️ Тип загрузки: {_display(item.loading_type)}",
            f"⚖️ Вес: {_display(item.weight)} т",
            f"📐 Объём: {_display(item.volume)} м³",
            f"💰 Ставка: {_display(item.price)} ₽",
            f"📅 Дата загрузки: {_display(item.loading_date)}",
            "",
            f"🔗 Ссылка: {_display(item.url)}",
        ]
    )


class NotificationService:
    def __init__(self, bot: Bot) -> None:
        self.bot = bot

    async def send_new_request(
        self,
        telegram_user_id: int,
        item: RequestItem,
    ) -> bool:
        try:
            await self.bot.send_message(
                chat_id=telegram_user_id,
                text=format_request_item(item),
            )
            return True
        except Exception:
            logger.exception(
                "Failed to send notification to telegram_user_id=%s, external_id=%s",
                telegram_user_id,
                item.external_id,
            )
            return False
