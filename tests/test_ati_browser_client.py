from types import SimpleNamespace

from app.ati.browser_client import RawLoadCard, _search_route_missing, parse_load_card


def test_parse_load_card_from_rendered_html_text() -> None:
    item = parse_load_card(
        RawLoadCard(
            text="\n".join(
                [
                    "Груз №123456",
                    "Москва -> Санкт-Петербург",
                    "Груз: оборудование",
                    "Тип загрузки: боковая",
                    "Вес: 12,5 т",
                    "Объём: 40 м3",
                    "Ставка: 45 000 ₽",
                    "Дата погрузки: завтра",
                ]
            ),
            url="https://loads.ati.su/loadinfo/123456",
        )
    )

    assert item is not None
    assert item.external_id == "123456"
    assert item.from_city == "Москва"
    assert item.to_city == "Санкт-Петербург"
    assert item.cargo_name == "оборудование"
    assert item.loading_type == "боковая"
    assert item.weight == 12.5
    assert item.volume == 40
    assert item.price == 45000
    assert item.loading_date == "завтра"


def test_parse_real_ati_table_row_text() -> None:
    item = parse_load_card(
        RawLoadCard(
            text="\n".join(
                [
                    "RUS",
                    "1082 км",
                    "1306 км",
                    "закр.+терм.",
                    "загр/выгр:задн.",
                    "отд.машина",
                    "3 / 42ТНП",
                    "Раменское",
                    "49 км",
                    "от Москва",
                    "Энгельс",
                    "Саратов",
                    "Балаково",
                    "готов 25 апр.-4 мая",
                    "Подробнее",
                    "Скрыто",
                    "ПОКАЗАТЬ КОНТАКТЫ И СТАВКУ",
                ]
            ),
            url="https://loads.ati.su/loadinfo/13a72d5f-ea88-4088-be7f-dac2f0f0e080",
        )
    )

    assert item is not None
    assert item.external_id == "13a72d5f-ea88-4088-be7f-dac2f0f0e080"
    assert "Москва" in item.from_city
    assert "Саратов" in item.to_city
    assert item.loading_type == "задняя"
    assert item.weight == 3
    assert item.volume == 42
    assert item.loading_date == "25 апр.-4 мая"


def test_parse_real_ati_row_date_without_space_before_ready_word() -> None:
    item = parse_load_card(
        RawLoadCard(
            text="\n".join(
                [
                    "RUS",
                    "457 км",
                    "тент.",
                    "6,2 / -Оборудование и запчасти",
                    "Москва (регион)",
                    "ближайшие крупные городаготов 6-8 мая",
                    "Севск г.",
                    "Брянская область",
                    "ПОКАЗАТЬ КОНТАКТЫ",
                ]
            ),
            url="https://loads.ati.su/loadinfo/0136ee38-f421-4456-991c-3989b2a7c5e1",
        )
    )

    assert item is not None
    assert item.loading_date == "6-8 мая"


def test_ati_search_route_is_required() -> None:
    filters = SimpleNamespace(
        from_city=None,
        to_city=None,
        min_price=None,
        max_weight=None,
        loading_date="сегодня",
        loading_type=None,
    )

    assert _search_route_missing(filters) is True


def test_ati_search_route_present_when_any_city_is_set() -> None:
    filters = SimpleNamespace(
        from_city=None,
        to_city="Москва",
        min_price=None,
        max_weight=None,
        loading_date="сегодня",
        loading_type=None,
    )

    assert _search_route_missing(filters) is False
