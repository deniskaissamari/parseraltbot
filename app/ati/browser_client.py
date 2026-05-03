import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TYPE_CHECKING

from playwright.async_api import Browser, Locator, Page, TimeoutError, async_playwright

from app.ati.schemas import RequestItem
from app.security import CredentialCipher
from app.services.filter_service import request_matches_filters

if TYPE_CHECKING:
    from app.db.models import User

logger = logging.getLogger(__name__)


class AtiBrowserClientError(RuntimeError):
    pass


class AtiCredentialsMissing(AtiBrowserClientError):
    pass


class AtiLoginFailed(AtiBrowserClientError):
    pass


class AtiLoginConfirmationRequired(AtiBrowserClientError):
    pass


class AtiSearchRequiresRoute(AtiBrowserClientError):
    pass


@dataclass(frozen=True)
class AtiBrowserSettings:
    login_url: str = "https://id.ati.su/login/"
    loads_url: str = "https://loads.ati.su/"
    state_dir: str = ".ati_browser_state"
    headless: bool = True
    timeout_seconds: int = 60


@dataclass(frozen=True)
class RawLoadCard:
    text: str
    url: str | None


class AtiBrowserClient:
    """Browser-based ATI.SU client that reads rendered HTML through Playwright."""

    requires_user_credentials = True

    def __init__(
        self,
        settings: AtiBrowserSettings,
        credential_cipher: CredentialCipher,
    ) -> None:
        self.settings = settings
        self.credential_cipher = credential_cipher
        self.state_dir = Path(settings.state_dir)
        self.timeout_ms = settings.timeout_seconds * 1000

    async def get_requests_by_filters(
        self,
        filters: object | None,
        *,
        user: "User | None" = None,
    ) -> list[RequestItem]:
        if user is None:
            raise AtiCredentialsMissing("Не найден пользователь Telegram.")
        if not user.ati_login or not user.ati_password_encrypted:
            raise AtiCredentialsMissing(
                "Сначала сохраните ATI-аккаунт командой /ati_account."
            )

        password = self.credential_cipher.decrypt(user.ati_password_encrypted)
        raw_cards = await self._fetch_load_cards(user, password, filters)
        items = [parse_load_card(card) for card in raw_cards]
        matched_items = [
            item
            for item in items
            if item is not None and request_matches_filters(item, filters)
        ]
        logger.info(
            "ATI parsed loads: raw_cards=%s parsed=%s matched=%s",
            len(raw_cards),
            len([item for item in items if item is not None]),
            len(matched_items),
        )
        return matched_items

    async def check_login(
        self,
        user: "User",
        confirmation_code: str | None = None,
    ) -> None:
        if not user.ati_login or not user.ati_password_encrypted:
            raise AtiCredentialsMissing(
                "Сначала сохраните ATI-аккаунт командой /ati_account."
            )

        password = self.credential_cipher.decrypt(user.ati_password_encrypted)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=self.settings.headless)
            try:
                context = await browser.new_context()
                page = await context.new_page()
                page.set_default_timeout(self.timeout_ms)
                await self._login(page, user.ati_login, password, confirmation_code)
                await self._save_state(context, user.id)
            finally:
                await browser.close()

    async def _fetch_load_cards(
        self,
        user: "User",
        password: str,
        filters: object | None,
    ) -> list[RawLoadCard]:
        self.state_dir.mkdir(parents=True, exist_ok=True)

        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=self.settings.headless)
            try:
                context = await self._new_context(browser, user.id)
                page = await context.new_page()
                page.set_default_timeout(self.timeout_ms)

                await page.goto(self.settings.loads_url, wait_until="domcontentloaded")
                if await self._looks_logged_out(page):
                    await self._login(page, user.ati_login or "", password)

                await page.goto(self.settings.loads_url, wait_until="domcontentloaded")
                await self._apply_filters(page, filters)
                cards = await self._extract_load_cards(page)
                await self._save_state(context, user.id)
                return cards
            finally:
                await browser.close()

    async def _new_context(self, browser: Browser, user_id: int):
        state_path = self._state_path(user_id)
        kwargs: dict[str, Any] = {
            "locale": "ru-RU",
            "viewport": {"width": 1440, "height": 1000},
        }
        if state_path.exists():
            kwargs["storage_state"] = str(state_path)
        return await browser.new_context(**kwargs)

    async def _save_state(self, context, user_id: int) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        await context.storage_state(path=str(self._state_path(user_id)))

    def _state_path(self, user_id: int) -> Path:
        return self.state_dir / f"ati_user_{user_id}.json"

    async def _looks_logged_out(self, page: Page) -> bool:
        login_locators = [
            page.get_by_role("link", name=re.compile("войти", re.I)),
            page.get_by_role("button", name=re.compile("войти", re.I)),
            page.locator("a[href*='login'], a[href*='id.ati.su']"),
        ]
        for locator in login_locators:
            try:
                if await locator.first.count() and await locator.first.is_visible():
                    return True
            except Exception:
                continue
        return False

    async def _login(
        self,
        page: Page,
        login: str,
        password: str,
        confirmation_code: str | None = None,
    ) -> None:
        await page.goto(self.settings.login_url, wait_until="domcontentloaded")
        await self._fill_first(
            page,
            [
                "input[name='login']",
                "input[name='username']",
                "input[name='email']",
                "input[type='email']",
                "input[type='text']",
            ],
            login,
        )
        await self._fill_first(
            page,
            ["input[name='password']", "input[type='password']"],
            password,
        )
        await self._click_first(
            page,
            [
                "button[type='submit']",
                "input[type='submit']",
                "text=/^\\s*Войти\\s*$/",
            ],
        )

        try:
            await page.wait_for_load_state("networkidle", timeout=self.timeout_ms)
        except TimeoutError:
            pass

        page_text = (await page.locator("body").inner_text()).lower()
        if "код" in page_text and ("подтверж" in page_text or "sms" in page_text):
            if confirmation_code is None:
                raise AtiLoginConfirmationRequired("ATI запросил код подтверждения.")
            await self._submit_confirmation_code(page, confirmation_code)

        if await page.locator("input[type='password']").count():
            visible_password = await page.locator("input[type='password']").first.is_visible()
            if visible_password:
                raise AtiLoginFailed(
                    "ATI не принял логин/пароль или запросил дополнительное подтверждение."
                )

    async def _fill_first(self, page: Page, selectors: list[str], value: str) -> None:
        for selector in selectors:
            locator = page.locator(selector).first
            try:
                if await locator.count() and await locator.is_visible():
                    await locator.fill(value)
                    return
            except Exception:
                continue
        raise AtiLoginFailed("Не нашел поле логина или пароля на странице ATI.")

    async def _click_first(self, page: Page, selectors: list[str]) -> None:
        for selector in selectors:
            locator = page.locator(selector).first
            try:
                if await locator.count() and await locator.is_visible():
                    await locator.click()
                    return
            except Exception:
                continue
        raise AtiLoginFailed("Не нашел кнопку входа на странице ATI.")

    async def _submit_confirmation_code(self, page: Page, code: str) -> None:
        await self._fill_first(
            page,
            [
                "input[name*='code']",
                "input[name*='Code']",
                "input[inputmode='numeric']",
                "input[type='tel']",
                "input[type='text']",
            ],
            code,
        )
        await self._click_first(
            page,
            [
                "button[type='submit']",
                "input[type='submit']",
                "text=/^\\s*(Продолжить|Подтвердить|Войти)\\s*$/",
            ],
        )
        try:
            await page.wait_for_load_state("networkidle", timeout=self.timeout_ms)
        except TimeoutError:
            pass

        page_text = (await page.locator("body").inner_text()).lower()
        if "код" in page_text and ("подтверж" in page_text or "sms" in page_text):
            raise AtiLoginFailed("ATI не принял код подтверждения.")

    async def _apply_filters(self, page: Page, filters: object | None) -> None:
        if _search_route_missing(filters):
            raise AtiSearchRequiresRoute(
                "ATI.SU требует указать город загрузки или город выгрузки для "
                "поиска грузов. Сейчас маршрут не задан, поэтому сайт не "
                "показывает выдачу."
            )

        await self._fill_city_search_field(
            page,
            ("Откуда", "Город загрузки"),
            _get_filter_value(filters, "from_city"),
        )
        await self._fill_city_search_field(
            page,
            ("Куда", "Город выгрузки"),
            _get_filter_value(filters, "to_city"),
        )
        await self._fill_search_field(
            page,
            ("Вес", "Вес, т"),
            _get_filter_value(filters, "max_weight"),
        )
        await self._fill_search_field(
            page,
            ("Оплата", "Ставка", "Цена"),
            _get_filter_value(filters, "min_price"),
        )
        await self._fill_loading_date_field(
            page,
            _get_filter_value(filters, "loading_date"),
        )
        await self._fill_search_field(
            page,
            ("Тип загрузки",),
            _get_filter_value(filters, "loading_type"),
        )

        await self._click_search(page)

    async def _fill_city_search_field(
        self,
        page: Page,
        labels: tuple[str, ...],
        value: object | None,
    ) -> None:
        if value is None or str(value).strip() == "":
            return

        text_value = str(value).strip()
        locator = await self._find_search_input(page, labels)
        if locator is None:
            logger.info("ATI city field not found: labels=%s value=%s", labels, text_value)
            return

        await locator.click()
        await locator.fill("")
        await locator.type(text_value, delay=40)
        await page.wait_for_timeout(900)

        selected = await self._select_autocomplete_option(page, text_value)
        if not selected:
            await page.keyboard.press("ArrowDown")
            await page.keyboard.press("Enter")
            await page.wait_for_timeout(700)
        await page.keyboard.press("Tab")

    async def _fill_search_field(
        self,
        page: Page,
        labels: tuple[str, ...],
        value: object | None,
    ) -> None:
        if value is None or str(value).strip() == "":
            return

        text_value = str(value).strip()
        for label in labels:
            candidates = [
                page.get_by_label(re.compile(label, re.I)).first,
                page.get_by_placeholder(re.compile(label, re.I)).first,
                page.locator(f"xpath=//*[contains(normalize-space(), '{label}')]/following::input[1]").first,
            ]
            for locator in candidates:
                try:
                    if await locator.count() and await locator.is_visible():
                        await locator.fill(text_value)
                        await page.keyboard.press("Enter")
                        await page.wait_for_timeout(500)
                        return
                except Exception:
                    continue

        logger.info("ATI search field not filled: labels=%s value=%s", labels, text_value)

    async def _fill_loading_date_field(
        self,
        page: Page,
        value: object | None,
    ) -> None:
        if value is None or str(value).strip() == "":
            return

        text_value = str(value).strip().lower()
        if text_value in {"сегодня", "завтра", "послезавтра"}:
            try:
                header = page.get_by_role(
                    "button",
                    name=re.compile("Дата погрузки", re.I),
                ).first
                if await header.count() and await header.is_visible():
                    await header.click()
                    await page.wait_for_timeout(300)

                    dropdown = page.locator(
                        "button[data-qa='dropdown-toggle-trigger']"
                    ).filter(
                        has_text=re.compile("сегодня|завтра", re.I)
                    ).first
                    if await dropdown.count() and await dropdown.is_visible():
                        await dropdown.click()
                        await page.wait_for_timeout(300)

                    choices_by_value = {
                        "сегодня": ("Только сегодня", "С сегодняшнего дня"),
                        "завтра": ("Только завтра", "С завтрашнего дня"),
                        "послезавтра": (
                            "Сегодня, завтра и послезавтра",
                        ),
                    }
                    for choice in choices_by_value[text_value]:
                        option = page.get_by_text(
                            re.compile(rf"^\s*{re.escape(choice)}\s*$", re.I)
                        ).first
                        if await option.count() and await option.is_visible():
                            await option.click()
                            await page.wait_for_timeout(500)
                            logger.info(
                                "ATI loading date filter selected: value=%s choice=%s",
                                text_value,
                                choice,
                            )
                            return
            except Exception:
                pass

        await self._fill_search_field(page, ("Дата погрузки", "Погрузка"), value)

    async def _find_search_input(
        self,
        page: Page,
        labels: tuple[str, ...],
    ) -> Locator | None:
        lowered_labels = " ".join(labels).lower()
        if "откуда" in lowered_labels or "загруз" in lowered_labels:
            locator = page.get_by_placeholder(re.compile("москва", re.I)).first
            try:
                if await locator.count() and await locator.is_visible():
                    return locator
            except Exception:
                pass

        if "куда" in lowered_labels or "выгруз" in lowered_labels:
            locator = page.get_by_placeholder(re.compile("санкт", re.I)).first
            try:
                if await locator.count() and await locator.is_visible():
                    return locator
            except Exception:
                pass

        for label in labels:
            candidates = [
                page.get_by_label(re.compile(label, re.I)).first,
                page.get_by_placeholder(re.compile(label, re.I)).first,
                page.locator(
                    f"xpath=//*[contains(normalize-space(), '{label}')]/following::input[1]"
                ).first,
            ]
            for locator in candidates:
                try:
                    if await locator.count() and await locator.is_visible():
                        return locator
                except Exception:
                    continue
        return None

    async def _select_autocomplete_option(self, page: Page, value: str) -> bool:
        value_re = re.compile(re.escape(value), re.I)
        option_locators = [
            page.get_by_role("option", name=value_re).first,
            page.locator("[role='listbox'] [role='option']").filter(has_text=value_re).first,
            page.locator("[role='menu'] *").filter(has_text=value_re).first,
            page.locator(
                "li, [class*='option'], [class*='suggest'], "
                "[class*='dropdown'], [class*='autocomplete']"
            ).filter(has_text=value_re).first,
        ]

        for locator in option_locators:
            try:
                await locator.wait_for(state="visible", timeout=2500)
                await locator.click()
                await page.wait_for_timeout(700)
                return True
            except Exception:
                continue

        return False

    async def _click_search(self, page: Page) -> None:
        locators = [
            page.get_by_role("button", name=re.compile("найти грузы", re.I)).first,
            page.get_by_text(re.compile("^\\s*Найти грузы\\s*$", re.I)).first,
            page.locator("button:has-text('Найти')").first,
        ]
        wait_after_click_ms = min(self.timeout_ms, 15000)
        for locator in locators:
            try:
                if await locator.count() and await locator.is_visible():
                    await locator.click()
                    try:
                        await page.wait_for_load_state(
                            "networkidle",
                            timeout=wait_after_click_ms,
                        )
                    except TimeoutError:
                        logger.info("ATI search networkidle timeout; continuing extraction")
                    await page.wait_for_timeout(1500)
                    await self._raise_for_search_validation(page)
                    return
            except Exception:
                continue

        await page.keyboard.press("Enter")
        try:
            await page.wait_for_load_state("networkidle", timeout=wait_after_click_ms)
        except TimeoutError:
            pass
        await page.wait_for_timeout(1500)
        await self._raise_for_search_validation(page)

    async def _raise_for_search_validation(self, page: Page) -> None:
        try:
            page_text = (await page.locator("body").inner_text(timeout=5000)).lower()
        except Exception:
            return

        if "укажите откуда или куда" in page_text:
            raise AtiSearchRequiresRoute(
                "ATI.SU требует указать город загрузки или город выгрузки для "
                "поиска грузов. Сейчас маршрут не задан, поэтому сайт не "
                "показывает выдачу."
            )

    async def _extract_load_cards(self, page: Page) -> list[RawLoadCard]:
        try:
            await page.locator("section[data-app='pretty-load'][data-load-id]").first.wait_for(
                state="attached",
                timeout=15000,
            )
        except TimeoutError:
            logger.info("ATI load rows were not attached before extraction")

        rows = await page.evaluate(
            """
            () => {
              const result = [];
              const seen = new Set();

              const pushRow = (node, href, id) => {
                const text = (node.innerText || "").trim();
                if (text.length < 20 || text.length > 5000) return;
                const key = id || href || text.slice(0, 200);
                if (seen.has(key)) return;
                seen.add(key);
                result.push({ text, url: href || null, id: id || null });
              };

              for (const section of Array.from(document.querySelectorAll(
                "section[data-app='pretty-load'][data-load-id], section[data-load-id], [data-load-id]"
              ))) {
                const id = section.getAttribute("data-load-id");
                const link = section.querySelector("a[href*='loadinfo']");
                const href = link ? (link.href || link.getAttribute("href")) : null;
                pushRow(section, href, id);
              }

              const anchors = Array.from(document.querySelectorAll(
                "a[href*='loadinfo'], a[href*='loads.ati.su/loadinfo']"
              ));
              for (const anchor of anchors) {
                const href = anchor.href || anchor.getAttribute("href") || "";
                if (!href || seen.has(href)) continue;

                let node = anchor.closest("section[data-load-id]") || anchor;
                let best = anchor;
                for (let i = 0; i < 12 && node.parentElement; i += 1) {
                  node = node.parentElement;
                  const text = (node.innerText || "").trim();
                  if (
                    text.length >= 80 &&
                    text.length <= 5000 &&
                    /показать контакты|скрыто|ставк|готов|RUS/i.test(text)
                  ) {
                    best = node;
                  }
                  if (text.length > (best.innerText || "").length && text.length <= 5000) {
                    best = node;
                  }
                }

                pushRow(best, href, null);
              }

              return result.slice(0, 100);
            }
            """
        )
        return [
            RawLoadCard(
                text=str(row.get("text") or ""),
                url=row.get("url") or _url_from_load_id(row.get("id")),
            )
            for row in rows
            if isinstance(row, dict)
        ]


def parse_load_card(card: RawLoadCard) -> RequestItem | None:
    text = _normalize_text(card.text)
    if not text:
        return None

    external_id = _extract_external_id(text, card.url) or _fallback_external_id(text)
    from_city, to_city = _extract_cities(text)
    weight, volume, cargo_name = _extract_weight_volume_cargo(text)
    return RequestItem(
        external_id=external_id,
        from_city=from_city or "не указано",
        to_city=to_city or "не указано",
        cargo_name=(
            _extract_labeled_value(text, ("Груз", "Наименование груза"))
            or cargo_name
        ),
        loading_type=_extract_loading_type(text),
        weight=weight or _extract_decimal(text, ("Вес", "Масса")),
        volume=volume or _extract_decimal(text, ("Объем", "Объём")),
        price=_extract_price(text),
        loading_date=_extract_loading_date(text),
        url=card.url,
    )


def _get_filter_value(filters: object | None, name: str) -> object | None:
    if filters is None:
        return None
    if isinstance(filters, dict):
        return filters.get(name)
    return getattr(filters, name, None)


def _search_route_missing(filters: object | None) -> bool:
    from_city = _get_filter_value(filters, "from_city")
    to_city = _get_filter_value(filters, "to_city")
    return _empty_filter_value(from_city) and _empty_filter_value(to_city)


def _empty_filter_value(value: object | None) -> bool:
    return value is None or str(value).strip() == ""


def _normalize_text(value: str) -> str:
    text = value.replace("\xa0", " ")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_labeled_value(text: str, labels: tuple[str, ...]) -> str | None:
    label_pattern = "|".join(re.escape(label) for label in labels)
    pattern = re.compile(rf"(?im)^\s*(?:{label_pattern})\s*[:\-]\s*(.+?)\s*$")
    match = pattern.search(text)
    if match is None:
        return None
    return _clean_value(match.group(1))


def _extract_cities(text: str) -> tuple[str | None, str | None]:
    from_city = _extract_labeled_value(text, ("Откуда", "Загрузка", "Город загрузки"))
    to_city = _extract_labeled_value(text, ("Куда", "Разгрузка", "Город выгрузки"))
    if from_city or to_city:
        return from_city, to_city

    route_text = _extract_ati_route_text(text)
    if route_text:
        return route_text, route_text

    route_match = re.search(
        r"(?im)^\s*([А-ЯA-ZЁ][^\n]{2,80}?)\s*(?:->|→|—|–|-)\s*([А-ЯA-ZЁ][^\n]{2,80}?)\s*$",
        text,
    )
    if route_match is None:
        return None, None

    return _clean_value(route_match.group(1)), _clean_value(route_match.group(2))


def _extract_ati_route_text(text: str) -> str | None:
    lines = _clean_lines(text)
    weight_index = _find_weight_line_index(lines)
    if weight_index is None:
        return None

    route_lines: list[str] = []
    for line in lines[weight_index + 1 :]:
        lower = line.lower()
        if (
            "показать контакты" in lower
            or lower == "скрыто"
            or lower.startswith("доступно ")
            or lower.startswith("приоритет ")
            or lower.startswith("добавлен")
            or lower.startswith("изм ")
            or re.fullmatch(r"\d+", line)
        ):
            break
        if line in {"Подробнее", "RUS"}:
            continue
        if re.fullmatch(r"\.{2,}", line):
            continue
        if re.fullmatch(r"\d+\s*км", line, flags=re.I):
            continue
        if re.fullmatch(r"от", line, flags=re.I):
            continue
        route_lines.append(line)

    if not route_lines:
        return None

    route_text = " ".join(route_lines)
    route_text = re.sub(r"\bготов\b", " готов", route_text, flags=re.I)
    return _clean_value(route_text)


def _extract_weight_volume_cargo(text: str) -> tuple[float | None, float | None, str | None]:
    lines = _clean_lines(text)
    weight_index = _find_weight_line_index(lines)
    if weight_index is None:
        return None, None, None

    combined = lines[weight_index]
    if weight_index + 1 < len(lines):
        combined = f"{combined}{lines[weight_index + 1]}"

    match = re.search(
        r"(?i)([0-9]+(?:[,.][0-9]+)?)\s*/\s*([0-9]+(?:[,.][0-9]+)?|-)?\s*(.*)",
        combined,
    )
    if match is None:
        return None, None, None

    weight = _to_float(match.group(1))
    volume = _to_float(match.group(2)) if match.group(2) and match.group(2) != "-" else None
    cargo = _clean_value(match.group(3))
    if cargo and re.fullmatch(r"[А-ЯA-Z]{2,}", cargo):
        cargo = None

    return weight, volume, cargo


def _find_weight_line_index(lines: list[str]) -> int | None:
    for index, line in enumerate(lines):
        if re.search(r"(?i)\b[0-9]+(?:[,.][0-9]+)?\s*/\s*(?:[0-9]+(?:[,.][0-9]+)?|-)", line):
            return index
    return None


def _clean_lines(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]


def _extract_decimal(text: str, labels: tuple[str, ...]) -> float | None:
    label_pattern = "|".join(re.escape(label) for label in labels)
    match = re.search(
        rf"(?i)(?:{label_pattern})\s*[:\-]?\s*([0-9]+(?:[,.][0-9]+)?)",
        text,
    )
    if match is None:
        return None
    try:
        return float(match.group(1).replace(",", "."))
    except ValueError:
        return None


def _extract_price(text: str) -> int | None:
    match = re.search(
        r"(?i)(?:Ставка|Цена|Стоимость|Оплата)?\s*([0-9][0-9\s.,]{3,})\s*(?:₽|р\.?|руб)",
        text,
    )
    if match is None:
        return None

    digits = re.sub(r"[^\d]", "", match.group(1))
    return int(digits) if digits else None


def _extract_loading_date(text: str) -> str | None:
    labeled = _extract_labeled_value(text, ("Дата загрузки", "Дата погрузки", "Погрузка"))
    if labeled:
        return labeled

    match = re.search(
        r"(?i)\bготов\s+([^\n]+)",
        text,
    )
    if match is not None:
        return _clean_value(match.group(1))

    match = re.search(
        r"(?i)\b\d{1,2}\s*(?:[-–]\s*\d{1,2})?\s*"
        r"(?:янв\.?|января|фев\.?|февраля|мар\.?|марта|апр\.?|апреля|"
        r"мая|июн\.?|июня|июл\.?|июля|авг\.?|августа|сен\.?|сент\.?|"
        r"сентября|окт\.?|октября|ноя\.?|ноября|дек\.?|декабря)\b",
        text,
    )
    if match is not None:
        return _clean_value(match.group(0))

    match = re.search(
        r"(?i)\b(сегодня|завтра|послезавтра|\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?)\b",
        text,
    )
    if match is None:
        return None
    return match.group(1)


def _extract_loading_type(text: str) -> str | None:
    labeled = _extract_labeled_value(text, ("Тип загрузки", "Способ загрузки"))
    if labeled:
        return labeled

    match = re.search(
        r"(?i)\b(?:загр/выгр|загрузка|выгрузка)\s*:\s*([^\n]+)",
        text,
    )
    if match is not None:
        return _normalize_loading_type(match.group(1))

    match = re.search(
        r"(?i)\b(задн\.?|бок\.?|верх\.?|задняя|боковая|верхняя|полная растентовка|растентовка)\b",
        text,
    )
    if match is None:
        return None
    return _normalize_loading_type(match.group(1))


def _normalize_loading_type(value: str) -> str | None:
    lower = value.strip().lower()
    parts: list[str] = []
    if "зад" in lower:
        parts.append("задняя")
    if "бок" in lower:
        parts.append("боковая")
    if "верх" in lower:
        parts.append("верхняя")
    if "растент" in lower:
        parts.append("растентовка")
    if parts:
        return ", ".join(dict.fromkeys(parts))
    return _clean_value(value)


def _extract_external_id(text: str, url: str | None) -> str | None:
    for value in (url, text):
        if not value:
            continue
        for pattern in (
            r"(?i)/loadinfo/([A-Za-z0-9_-]+)",
            r"(?i)(?:loadId|load_id|cargoId|cargo_id|id)=([A-Za-z0-9_-]+)",
            r"(?i)\b(?:заявк[аи]|груз)\s*№?\s*([A-Za-z0-9_-]{4,})",
        ):
            match = re.search(pattern, value)
            if match is not None:
                return match.group(1)
    return None


def _fallback_external_id(text: str) -> str:
    return "html:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def _url_from_load_id(value) -> str | None:
    if not value:
        return None
    return f"https://loads.ati.su/loadinfo/{value}"


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value.replace(",", ".").replace(" ", ""))
    except ValueError:
        return None


def _clean_value(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip(" \t\n\r:-—–")
    return cleaned[:255] if cleaned else None
