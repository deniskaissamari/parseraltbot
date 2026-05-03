from datetime import datetime

from pydantic import BaseModel


class RequestItem(BaseModel):
    external_id: str
    from_city: str
    to_city: str
    cargo_name: str | None = None
    loading_type: str | None = None
    weight: float | None = None
    volume: float | None = None
    price: int | None = None
    loading_date: str | None = None
    url: str | None = None
    created_at: datetime | None = None
