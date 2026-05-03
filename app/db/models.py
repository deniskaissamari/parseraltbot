from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_user_id: Mapped[int] = mapped_column(
        BigInteger,
        unique=True,
        index=True,
        nullable=False,
    )
    monitoring_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    ati_login: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ati_password_encrypted: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    ati_login_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    filters: Mapped["Filter | None"] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        uselist=False,
    )
    sent_items: Mapped[list["SentItem"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class Filter(Base):
    __tablename__ = "filters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    from_city: Mapped[str | None] = mapped_column(String(255), nullable=True)
    to_city: Mapped[str | None] = mapped_column(String(255), nullable=True)
    min_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    loading_date: Mapped[str | None] = mapped_column(String(255), nullable=True)
    loading_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Legacy column kept so existing SQLite databases continue to open cleanly.
    cargo_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    user: Mapped[User] = relationship(back_populates="filters")


class SentItem(Base):
    __tablename__ = "sent_items"
    __table_args__ = (
        UniqueConstraint("user_id", "external_id", name="uq_sent_items_user_external"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    user: Mapped[User] = relationship(back_populates="sent_items")
