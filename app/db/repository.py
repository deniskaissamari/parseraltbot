from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Filter, SentItem, User, utc_now


class Repository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create_user(self, telegram_user_id: int) -> User:
        user = await self.get_user_by_telegram_id(telegram_user_id)
        if user is not None:
            return user

        user = User(telegram_user_id=telegram_user_id)
        self.session.add(user)

        try:
            await self.session.commit()
            await self.session.refresh(user)
            return user
        except IntegrityError:
            await self.session.rollback()
            existing_user = await self.get_user_by_telegram_id(telegram_user_id)
            if existing_user is None:
                raise
            return existing_user

    async def get_user_by_telegram_id(self, telegram_user_id: int) -> User | None:
        result = await self.session.execute(
            select(User).where(User.telegram_user_id == telegram_user_id)
        )
        return result.scalar_one_or_none()

    async def get_user_by_id(self, user_id: int) -> User | None:
        result = await self.session.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def get_active_users(self) -> list[User]:
        result = await self.session.execute(
            select(User)
            .where(User.monitoring_enabled.is_(True))
            .order_by(User.id.asc())
        )
        return list(result.scalars().all())

    async def set_monitoring_enabled(
        self,
        telegram_user_id: int,
        enabled: bool,
    ) -> User:
        user = await self.get_or_create_user(telegram_user_id)
        user.monitoring_enabled = enabled
        await self.session.commit()
        await self.session.refresh(user)
        return user

    async def update_ati_credentials(
        self,
        telegram_user_id: int,
        *,
        login: str,
        encrypted_password: str,
    ) -> User:
        user = await self.get_or_create_user(telegram_user_id)
        user.ati_login = login
        user.ati_password_encrypted = encrypted_password
        user.ati_login_updated_at = utc_now()
        await self.session.commit()
        await self.session.refresh(user)
        return user

    async def clear_ati_credentials(self, telegram_user_id: int) -> User:
        user = await self.get_or_create_user(telegram_user_id)
        user.ati_login = None
        user.ati_password_encrypted = None
        user.ati_login_updated_at = None
        await self.session.commit()
        await self.session.refresh(user)
        return user

    async def get_filters_for_user(self, user_id: int) -> Filter | None:
        result = await self.session.execute(
            select(Filter).where(Filter.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_or_create_filter(self, user_id: int) -> Filter:
        filters = await self.get_filters_for_user(user_id)
        if filters is not None:
            return filters

        filters = Filter(user_id=user_id)
        self.session.add(filters)
        await self.session.commit()
        await self.session.refresh(filters)
        return filters

    async def update_filters(
        self,
        user_id: int,
        *,
        from_city: str | None,
        to_city: str | None,
        min_price: int | None,
        max_weight: float | None,
        loading_date: str | None,
        loading_type: str | None,
    ) -> Filter:
        filters = await self.get_or_create_filter(user_id)
        filters.from_city = from_city
        filters.to_city = to_city
        filters.min_price = min_price
        filters.max_weight = max_weight
        filters.loading_date = loading_date
        filters.loading_type = loading_type
        filters.cargo_type = None

        await self.session.commit()
        await self.session.refresh(filters)
        return filters

    async def update_filters_for_telegram_user(
        self,
        telegram_user_id: int,
        *,
        from_city: str | None,
        to_city: str | None,
        min_price: int | None,
        max_weight: float | None,
        loading_date: str | None,
        loading_type: str | None,
    ) -> Filter:
        user = await self.get_or_create_user(telegram_user_id)
        return await self.update_filters(
            user.id,
            from_city=from_city,
            to_city=to_city,
            min_price=min_price,
            max_weight=max_weight,
            loading_date=loading_date,
            loading_type=loading_type,
        )

    async def was_sent(self, user_id: int, external_id: str) -> bool:
        result = await self.session.execute(
            select(SentItem.id).where(
                SentItem.user_id == user_id,
                SentItem.external_id == external_id,
            )
        )
        return result.scalar_one_or_none() is not None

    async def mark_sent(self, user_id: int, external_id: str) -> bool:
        sent_item = SentItem(user_id=user_id, external_id=external_id)
        self.session.add(sent_item)

        try:
            await self.session.commit()
            return True
        except IntegrityError:
            await self.session.rollback()
            return False
