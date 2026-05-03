import asyncio
import logging
from datetime import datetime, timezone
from typing import Protocol, TYPE_CHECKING

from app.ati.schemas import RequestItem
from app.services.filter_service import request_matches_filters

if TYPE_CHECKING:
    from app.db.models import User

logger = logging.getLogger(__name__)


class AtiClientProtocol(Protocol):
    async def get_requests_by_filters(
        self,
        filters: object | None,
        *,
        user: "User | None" = None,
    ) -> list[RequestItem]:
        ...


class MockAtiClient:
    """Локальный источник заявок для разработки без реального ATI.SU."""

    def __init__(self, requests: list[RequestItem] | None = None) -> None:
        self._requests = requests if requests is not None else self._default_requests()

    async def get_requests_by_filters(
        self,
        filters: object | None,
        *,
        user: "User | None" = None,
    ) -> list[RequestItem]:
        await asyncio.sleep(0)
        return [
            request
            for request in self._requests
            if request_matches_filters(request, filters)
        ]

    def set_requests(self, requests: list[RequestItem]) -> None:
        self._requests = requests

    def add_request(self, request: RequestItem) -> None:
        self._requests.append(request)

    @staticmethod
    def _default_requests() -> list[RequestItem]:
        now = datetime.now(timezone.utc)
        return [
            RequestItem(
                external_id="mock-001",
                from_city="Санкт-Петербург",
                to_city="Москва",
                cargo_name="оборудование",
                loading_type="задняя",
                weight=12.5,
                volume=40.0,
                price=45000,
                loading_date="завтра",
                url="https://ati.su/mock/request/mock-001",
                created_at=now,
            ),
            RequestItem(
                external_id="mock-002",
                from_city="Казань",
                to_city="Самара",
                cargo_name="стройматериалы",
                loading_type="боковая",
                weight=18.0,
                volume=60.0,
                price=30000,
                loading_date="сегодня",
                url="https://ati.su/mock/request/mock-002",
                created_at=now,
            ),
            RequestItem(
                external_id="mock-003",
                from_city="Москва",
                to_city="Воронеж",
                cargo_name=None,
                loading_type=None,
                weight=None,
                volume=None,
                price=None,
                loading_date=None,
                url=None,
                created_at=now,
            ),
            RequestItem(
                external_id="mock-004",
                from_city="Москва",
                to_city="Саратов",
                cargo_name="продукты",
                loading_type="верхняя",
                weight=5.0,
                volume=24.0,
                price=65000,
                loading_date="сегодня",
                url="https://ati.su/mock/request/mock-004",
                created_at=now,
            ),
            RequestItem(
                external_id="mock-005",
                from_city="Москва",
                to_city="Санкт-Петербург",
                cargo_name="оборудование",
                loading_type="полная растентовка",
                weight=3.5,
                volume=18.0,
                price=42000,
                loading_date="завтра",
                url="https://ati.su/mock/request/mock-005",
                created_at=now,
            ),
            RequestItem(
                external_id="mock-006",
                from_city="Екатеринбург",
                to_city="Москва",
                cargo_name="запчасти",
                loading_type="боковая",
                weight=8.0,
                volume=30.0,
                price=70000,
                loading_date="послезавтра",
                url="https://ati.su/mock/request/mock-006",
                created_at=now,
            ),
        ]
