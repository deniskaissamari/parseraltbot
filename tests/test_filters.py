from datetime import date
from types import SimpleNamespace

from app.ati.schemas import RequestItem
from app.services.filter_service import _loading_date_matches, request_matches_filters


def test_from_city_filter() -> None:
    item = RequestItem(
        external_id="1",
        from_city="Санкт-Петербург",
        to_city="Москва",
    )
    filters = SimpleNamespace(
        from_city="санкт-петербург",
        to_city=None,
        min_price=None,
        max_weight=None,
        loading_date=None,
        loading_type=None,
    )

    assert request_matches_filters(item, filters) is True


def test_to_city_filter() -> None:
    item = RequestItem(
        external_id="1",
        from_city="Казань",
        to_city="Самара",
    )
    filters = SimpleNamespace(
        from_city=None,
        to_city="САМАРА",
        min_price=None,
        max_weight=None,
        loading_date=None,
        loading_type=None,
    )

    assert request_matches_filters(item, filters) is True


def test_empty_filters_match_all() -> None:
    item = RequestItem(
        external_id="1",
        from_city="Любой город",
        to_city="Другой город",
        cargo_name=None,
        weight=None,
        price=None,
    )
    filters = SimpleNamespace(
        from_city=None,
        to_city=None,
        min_price=None,
        max_weight=None,
        loading_date=None,
        loading_type=None,
    )

    assert request_matches_filters(item, filters) is True


def test_loading_date_filter() -> None:
    item = RequestItem(
        external_id="1",
        from_city="Москва",
        to_city="Саратов",
        loading_date="завтра, 04.05",
    )
    filters = SimpleNamespace(
        from_city=None,
        to_city=None,
        min_price=None,
        max_weight=None,
        loading_date="завтра",
        loading_type=None,
    )

    assert request_matches_filters(item, filters) is True


def test_loading_date_filter_matches_ati_russian_date_range() -> None:
    assert _loading_date_matches(
        "3-4 мая",
        "сегодня",
        today=date(2026, 5, 3),
    )


def test_loading_date_filter_rejects_range_without_target_day() -> None:
    assert not _loading_date_matches(
        "6-8 мая",
        "сегодня",
        today=date(2026, 5, 3),
    )


def test_loading_date_filter_matches_cross_month_range() -> None:
    assert _loading_date_matches(
        "25 апр.-4 мая",
        "завтра",
        today=date(2026, 5, 3),
    )


def test_loading_type_filter() -> None:
    item = RequestItem(
        external_id="1",
        from_city="Москва",
        to_city="Саратов",
        loading_type="боковая загрузка",
    )
    filters = SimpleNamespace(
        from_city=None,
        to_city=None,
        min_price=None,
        max_weight=None,
        loading_date=None,
        loading_type="боковая",
    )

    assert request_matches_filters(item, filters) is True


def test_city_filter_allows_region_suffix() -> None:
    item = RequestItem(
        external_id="1",
        from_city="Саратов, Саратовская область",
        to_city="Москва",
    )
    filters = SimpleNamespace(
        from_city="Саратов",
        to_city=None,
        min_price=None,
        max_weight=None,
        loading_date=None,
        loading_type=None,
    )

    assert request_matches_filters(item, filters) is True


def test_unknown_price_does_not_reject_after_site_filtering() -> None:
    item = RequestItem(
        external_id="1",
        from_city="Москва",
        to_city="Саратов",
        price=None,
    )
    filters = SimpleNamespace(
        from_city="Москва",
        to_city="Саратов",
        min_price=50000,
        max_weight=None,
        loading_date=None,
        loading_type=None,
    )

    assert request_matches_filters(item, filters) is True
