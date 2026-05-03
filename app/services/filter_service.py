import re
from datetime import date, timedelta
from typing import Any

from app.ati.schemas import RequestItem


_MONTHS = {
    "янв": 1,
    "январ": 1,
    "фев": 2,
    "феврал": 2,
    "мар": 3,
    "март": 3,
    "апр": 4,
    "апрел": 4,
    "ма": 5,
    "май": 5,
    "июн": 6,
    "июл": 7,
    "авг": 8,
    "сент": 9,
    "сен": 9,
    "окт": 10,
    "ноя": 11,
    "дек": 12,
}

_MONTH_PATTERN = (
    r"янв\.?|января|фев\.?|февраля|мар\.?|марта|апр\.?|апреля|"
    r"мая|май|июн\.?|июня|июл\.?|июля|авг\.?|августа|сен\.?|"
    r"сент\.?|сентября|окт\.?|октября|ноя\.?|ноября|дек\.?|декабря"
)


def _get_value(filters: Any, name: str) -> Any:
    if filters is None:
        return None
    if isinstance(filters, dict):
        return filters.get(name)
    return getattr(filters, name, None)


def _is_empty(value: Any) -> bool:
    return value is None or str(value).strip() == ""


def _text_matches(item_value: str | None, filter_value: str | None) -> bool:
    if _is_empty(filter_value):
        return True
    if _is_empty(item_value):
        return False

    return str(item_value).strip().lower() == str(filter_value).strip().lower()


def _city_matches(item_value: str | None, filter_value: str | None) -> bool:
    if _is_empty(filter_value):
        return True
    if _is_empty(item_value):
        return False

    item_text = str(item_value).strip().lower()
    filter_text = str(filter_value).strip().lower()
    return filter_text in item_text or item_text in filter_text


def _text_contains_match(item_value: str | None, filter_value: str | None) -> bool:
    if _is_empty(filter_value):
        return True
    if _is_empty(item_value):
        return False

    item_text = str(item_value).strip().lower()
    filter_text = str(filter_value).strip().lower()
    return filter_text in item_text or item_text in filter_text


def _loading_date_matches(
    item_value: str | None,
    filter_value: str | None,
    *,
    today: date | None = None,
) -> bool:
    if _is_empty(filter_value):
        return True
    if _is_empty(item_value):
        return False

    item_text = str(item_value).strip().lower()
    filter_text = str(filter_value).strip().lower()
    if filter_text in item_text or item_text in filter_text:
        return True

    current_date = today or date.today()
    filter_target = _relative_date(filter_text, current_date)
    item_target = _relative_date(item_text, current_date)
    item_ranges = _extract_date_ranges(item_text, current_date)
    filter_ranges = _extract_date_ranges(filter_text, current_date)

    if filter_target is not None and item_target is not None:
        return filter_target == item_target
    if filter_target is not None:
        return any(start <= filter_target <= end for start, end in item_ranges)
    if item_target is not None:
        return any(start <= item_target <= end for start, end in filter_ranges)

    return any(
        item_start <= filter_end and filter_start <= item_end
        for item_start, item_end in item_ranges
        for filter_start, filter_end in filter_ranges
    )


def _relative_date(value: str, today: date) -> date | None:
    if "послезавтра" in value:
        return today + timedelta(days=2)
    if "завтра" in value:
        return today + timedelta(days=1)
    if "сегодня" in value:
        return today
    return None


def _extract_date_ranges(value: str, today: date) -> list[tuple[date, date]]:
    ranges: list[tuple[date, date]] = []

    numeric_pattern = re.compile(
        r"\b(?P<sd>\d{1,2})[./](?P<sm>\d{1,2})(?:[./](?P<sy>\d{2,4}))?"
        r"(?:\s*[-–]\s*(?P<ed>\d{1,2})[./](?P<em>\d{1,2})"
        r"(?:[./](?P<ey>\d{2,4}))?)?\b"
    )
    for match in numeric_pattern.finditer(value):
        start = _build_date(
            int(match.group("sd")),
            int(match.group("sm")),
            today,
            match.group("sy"),
        )
        end = start
        if match.group("ed") and match.group("em"):
            end = _build_date(
                int(match.group("ed")),
                int(match.group("em")),
                today,
                match.group("ey") or match.group("sy"),
            )
        if start and end:
            ranges.append(_ordered_range(start, end))

    month_range_pattern = re.compile(
        rf"\b(?P<sd>\d{{1,2}})\s*(?P<sm>{_MONTH_PATTERN})?"
        rf"\s*[-–]\s*(?P<ed>\d{{1,2}})\s*(?P<em>{_MONTH_PATTERN})\b",
        re.I,
    )
    for match in month_range_pattern.finditer(value):
        end_month = _month_number(match.group("em"))
        start_month = _month_number(match.group("sm")) or end_month
        if start_month is None or end_month is None:
            continue
        start = _build_date(int(match.group("sd")), start_month, today)
        end = _build_date(int(match.group("ed")), end_month, today)
        if start and end:
            ranges.append(_ordered_range(start, end))

    single_month_pattern = re.compile(
        rf"\b(?P<day>\d{{1,2}})\s*(?P<month>{_MONTH_PATTERN})\b",
        re.I,
    )
    for match in single_month_pattern.finditer(value):
        month = _month_number(match.group("month"))
        if month is None:
            continue
        exact_date = _build_date(int(match.group("day")), month, today)
        if exact_date:
            ranges.append((exact_date, exact_date))

    return ranges


def _month_number(value: str | None) -> int | None:
    if not value:
        return None
    normalized = value.strip().lower().replace(".", "")
    for prefix, month in _MONTHS.items():
        if normalized.startswith(prefix):
            return month
    return None


def _build_date(
    day: int,
    month: int,
    today: date,
    year_text: str | None = None,
) -> date | None:
    if year_text:
        year = int(year_text)
        if year < 100:
            year += 2000
    else:
        year = today.year

    try:
        result = date(year, month, day)
    except ValueError:
        return None

    if year_text is None and result < today - timedelta(days=180):
        try:
            result = date(year + 1, month, day)
        except ValueError:
            return None
    return result


def _ordered_range(start: date, end: date) -> tuple[date, date]:
    if end < start:
        try:
            end = date(end.year + 1, end.month, end.day)
        except ValueError:
            pass
    return start, end


def request_matches_filters(item: RequestItem, filters: Any) -> bool:
    """Проверяет одну заявку по фильтрам пользователя.

    Пустой фильтр не применяется. Текст сравнивается без учета регистра.
    """
    if filters is None:
        return True

    from_city = _get_value(filters, "from_city")
    to_city = _get_value(filters, "to_city")
    min_price = _get_value(filters, "min_price")
    max_weight = _get_value(filters, "max_weight")
    loading_date = _get_value(filters, "loading_date")
    loading_type = _get_value(filters, "loading_type")

    if not _city_matches(item.from_city, from_city):
        return False

    if not _city_matches(item.to_city, to_city):
        return False

    if not _loading_date_matches(item.loading_date, loading_date):
        return False

    if not _text_contains_match(item.loading_type, loading_type):
        return False

    if not _is_empty(min_price):
        if item.price is not None and item.price < int(min_price):
            return False

    if not _is_empty(max_weight):
        if item.weight is not None and item.weight > float(max_weight):
            return False

    return True
