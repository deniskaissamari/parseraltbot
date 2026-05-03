from app.db.repository import Repository


class DeduplicationService:
    def __init__(self, repository: Repository) -> None:
        self.repository = repository

    async def was_already_sent(self, user_id: int, external_id: str) -> bool:
        return await self.repository.was_sent(user_id, external_id)

    async def mark_as_sent(self, user_id: int, external_id: str) -> bool:
        return await self.repository.mark_sent(user_id, external_id)

