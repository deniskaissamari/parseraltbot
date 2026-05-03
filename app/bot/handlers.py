import logging

from aiogram import Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ati.browser_client import AtiLoginConfirmationRequired
from app.bot.keyboards import main_menu_keyboard
from app.bot.messages import (
    ATI_ACCOUNT_BUTTON,
    ATI_ACCOUNT_CODE_TEXT,
    ATI_ACCOUNT_INTRO_TEXT,
    ATI_ACCOUNT_LOGIN_CHECK_FAILED_TEXT,
    ATI_ACCOUNT_PASSWORD_TEXT,
    ATI_ACCOUNT_SAVED_TEXT,
    CHECK_NOW_BUTTON,
    FILTERS_INTRO_TEXT,
    FILTERS_SAVED_TEXT,
    HELP_BUTTON,
    HELP_TEXT,
    MY_FILTERS_BUTTON,
    SET_FILTERS_BUTTON,
    START_MONITORING_BUTTON,
    START_TEXT,
    STOP_MONITORING_BUTTON,
)
from app.bot.states import AtiAccountSetup, FilterSetup
from app.db.models import Filter
from app.db.repository import Repository
from app.security import CredentialCipher
from app.services.monitoring_service import MonitoringService

router = Router(name="ati_monitoring_bot")
logger = logging.getLogger(__name__)
FILTER_CALLBACK_PREFIX = "filter_choice"
LOADING_DATE_CHOICES = {
    "today": "сегодня",
    "tomorrow": "завтра",
    "after_tomorrow": "послезавтра",
    "any": None,
}
LOADING_TYPE_CHOICES = {
    "rear": "задняя",
    "side": "боковая",
    "top": "верхняя",
    "full_tent": "полная растентовка",
    "any": None,
}

MENU_BUTTON_TEXTS = {
    ATI_ACCOUNT_BUTTON,
    CHECK_NOW_BUTTON,
    HELP_BUTTON,
    MY_FILTERS_BUTTON,
    SET_FILTERS_BUTTON,
    START_MONITORING_BUTTON,
    STOP_MONITORING_BUTTON,
}


def setup_handlers(
    dispatcher: Dispatcher,
    session_factory: async_sessionmaker[AsyncSession],
    monitoring_service: MonitoringService,
    credential_cipher: CredentialCipher,
) -> None:
    dispatcher["session_factory"] = session_factory
    dispatcher["monitoring_service"] = monitoring_service
    dispatcher["credential_cipher"] = credential_cipher
    dispatcher.include_router(router)


def _telegram_user_id(message: Message) -> int | None:
    if message.from_user is None:
        return None
    return message.from_user.id


def _clean_optional_text(text: str | None) -> str | None:
    if text is None:
        return None

    value = text.strip()
    if value == "" or value in {"-", "—"} or value.lower() == "пропустить":
        return None
    return value


def _is_menu_or_command(text: str | None) -> bool:
    if text is None:
        return False

    value = text.strip()
    return value.startswith("/") or value in MENU_BUTTON_TEXTS


async def _reject_menu_button_during_filter_setup(message: Message) -> bool:
    if not _is_menu_or_command(message.text):
        return False

    await message.answer(
        "Сейчас идет пошаговая настройка. Введите значение или '-' для пропуска, "
        "если это фильтр. Чтобы выйти из настройки, отправьте /cancel."
    )
    return True


def _parse_optional_int(text: str | None) -> int | None:
    value = _clean_optional_text(text)
    if value is None:
        return None
    return int(value.replace(" ", ""))


def _parse_optional_float(text: str | None) -> float | None:
    value = _clean_optional_text(text)
    if value is None:
        return None
    return float(value.replace(",", ".").replace(" ", ""))


def _format_value(value: object | None) -> str:
    if value is None or str(value).strip() == "":
        return "не указан"
    return str(value)


def _choice_keyboard(field: str, rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=f"{FILTER_CALLBACK_PREFIX}:{field}:{value}",
                )
                for label, value in row
            ]
            for row in rows
        ]
    )


def _loading_date_keyboard() -> InlineKeyboardMarkup:
    return _choice_keyboard(
        "loading_date",
        [
            [("Сегодня", "today"), ("Завтра", "tomorrow")],
            [("Послезавтра", "after_tomorrow"), ("Любая дата", "any")],
        ],
    )


def _loading_type_keyboard() -> InlineKeyboardMarkup:
    return _choice_keyboard(
        "loading_type",
        [
            [("Задняя", "rear"), ("Боковая", "side")],
            [("Верхняя", "top"), ("Полная растентовка", "full_tent")],
            [("Любой тип", "any")],
        ],
    )


def _loading_date_prompt() -> str:
    return "Выберите дату погрузки кнопкой или напишите свою:"


def _loading_type_prompt() -> str:
    return "Выберите тип загрузки кнопкой или напишите свой:"


def format_filters(filters: Filter | None) -> str:
    if filters is None:
        return "Фильтры пока не настроены. Сейчас подходят все заявки."

    return "\n".join(
        [
            "Текущие фильтры:",
            f"Город загрузки: {_format_value(filters.from_city)}",
            f"Город выгрузки: {_format_value(filters.to_city)}",
            f"Минимальная ставка: {_format_value(filters.min_price)}",
            f"Максимальный вес: {_format_value(filters.max_weight)}",
            f"Дата погрузки: {_format_value(filters.loading_date)}",
            f"Тип загрузки: {_format_value(filters.loading_type)}",
        ]
    )


async def _get_or_create_user(
    session_factory: async_sessionmaker[AsyncSession],
    telegram_user_id: int,
):
    async with session_factory() as session:
        repository = Repository(session)
        return await repository.get_or_create_user(telegram_user_id)


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    state: FSMContext,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    telegram_user_id = _telegram_user_id(message)
    if telegram_user_id is None:
        return

    await state.clear()
    await _get_or_create_user(session_factory, telegram_user_id)
    await message.answer(START_TEXT, reply_markup=main_menu_keyboard())


@router.message(Command("help"))
@router.message(F.text == HELP_BUTTON)
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT, reply_markup=main_menu_keyboard())


@router.message(Command("filters"))
@router.message(F.text == SET_FILTERS_BUTTON)
async def cmd_filters(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(FilterSetup.from_city)
    await message.answer(FILTERS_INTRO_TEXT, reply_markup=ReplyKeyboardRemove())


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Настройка фильтров отменена.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(FilterSetup.from_city)
async def process_from_city(message: Message, state: FSMContext) -> None:
    if await _reject_menu_button_during_filter_setup(message):
        return

    await state.update_data(from_city=_clean_optional_text(message.text))
    await state.set_state(FilterSetup.to_city)
    await message.answer("Введите город выгрузки:")


@router.message(FilterSetup.to_city)
async def process_to_city(message: Message, state: FSMContext) -> None:
    if await _reject_menu_button_during_filter_setup(message):
        return

    await state.update_data(to_city=_clean_optional_text(message.text))
    await state.set_state(FilterSetup.min_price)
    await message.answer("Введите минимальную ставку в рублях:")


@router.message(FilterSetup.min_price)
async def process_min_price(message: Message, state: FSMContext) -> None:
    if await _reject_menu_button_during_filter_setup(message):
        return

    try:
        min_price = _parse_optional_int(message.text)
    except ValueError:
        await message.answer("Введите целое число, например 30000, или '-'.")
        return

    await state.update_data(min_price=min_price)
    await state.set_state(FilterSetup.max_weight)
    await message.answer("Введите максимальный вес в тоннах:")


@router.message(FilterSetup.max_weight)
async def process_max_weight(message: Message, state: FSMContext) -> None:
    if await _reject_menu_button_during_filter_setup(message):
        return

    try:
        max_weight = _parse_optional_float(message.text)
    except ValueError:
        await message.answer("Введите число, например 20 или 12.5, либо '-'.")
        return

    await state.update_data(max_weight=max_weight)
    await state.set_state(FilterSetup.loading_date)
    await message.answer(
        _loading_date_prompt(),
        reply_markup=_loading_date_keyboard(),
    )


@router.message(FilterSetup.loading_date)
async def process_loading_date(message: Message, state: FSMContext) -> None:
    if await _reject_menu_button_during_filter_setup(message):
        return

    await state.update_data(loading_date=_clean_optional_text(message.text))
    await state.set_state(FilterSetup.loading_type)
    await message.answer(
        _loading_type_prompt(),
        reply_markup=_loading_type_keyboard(),
    )


@router.callback_query(
    FilterSetup.loading_date,
    F.data.startswith(f"{FILTER_CALLBACK_PREFIX}:loading_date:"),
)
async def process_loading_date_choice(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    _, _, choice = (callback.data or "").split(":", maxsplit=2)
    await state.update_data(loading_date=LOADING_DATE_CHOICES.get(choice))
    await state.set_state(FilterSetup.loading_type)
    await callback.answer()

    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            _loading_type_prompt(),
            reply_markup=_loading_type_keyboard(),
        )


@router.message(FilterSetup.loading_type)
async def process_loading_type(
    message: Message,
    state: FSMContext,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if await _reject_menu_button_during_filter_setup(message):
        return

    telegram_user_id = _telegram_user_id(message)
    if telegram_user_id is None:
        return

    await state.update_data(loading_type=_clean_optional_text(message.text))
    data = await state.get_data()

    async with session_factory() as session:
        repository = Repository(session)
        await repository.update_filters_for_telegram_user(
            telegram_user_id,
            from_city=data.get("from_city"),
            to_city=data.get("to_city"),
            min_price=data.get("min_price"),
            max_weight=data.get("max_weight"),
            loading_date=data.get("loading_date"),
            loading_type=data.get("loading_type"),
        )

    await state.clear()
    await message.answer(FILTERS_SAVED_TEXT, reply_markup=main_menu_keyboard())


@router.callback_query(
    FilterSetup.loading_type,
    F.data.startswith(f"{FILTER_CALLBACK_PREFIX}:loading_type:"),
)
async def process_loading_type_choice(
    callback: CallbackQuery,
    state: FSMContext,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if callback.from_user is None:
        return

    _, _, choice = (callback.data or "").split(":", maxsplit=2)
    await state.update_data(loading_type=LOADING_TYPE_CHOICES.get(choice))
    data = await state.get_data()

    async with session_factory() as session:
        repository = Repository(session)
        await repository.update_filters_for_telegram_user(
            callback.from_user.id,
            from_city=data.get("from_city"),
            to_city=data.get("to_city"),
            min_price=data.get("min_price"),
            max_weight=data.get("max_weight"),
            loading_date=data.get("loading_date"),
            loading_type=data.get("loading_type"),
        )

    await state.clear()
    await callback.answer()

    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            FILTERS_SAVED_TEXT,
            reply_markup=main_menu_keyboard(),
        )


@router.message(Command("status"))
async def cmd_status(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    telegram_user_id = _telegram_user_id(message)
    if telegram_user_id is None:
        return

    async with session_factory() as session:
        repository = Repository(session)
        user = await repository.get_or_create_user(telegram_user_id)
        filters = await repository.get_filters_for_user(user.id)

    monitoring_status = "включены" if user.monitoring_enabled else "выключены"
    ati_status = "сохранен" if user.ati_login and user.ati_password_encrypted else "не сохранен"
    await message.answer(
        f"Уведомления: {monitoring_status}\n"
        f"ATI-аккаунт: {ati_status}\n\n"
        f"{format_filters(filters)}",
        reply_markup=main_menu_keyboard(),
    )


@router.message(F.text == MY_FILTERS_BUTTON)
async def show_my_filters(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    telegram_user_id = _telegram_user_id(message)
    if telegram_user_id is None:
        return

    async with session_factory() as session:
        repository = Repository(session)
        user = await repository.get_or_create_user(telegram_user_id)
        filters = await repository.get_filters_for_user(user.id)

    await message.answer(format_filters(filters), reply_markup=main_menu_keyboard())


@router.message(Command("ati_account"))
@router.message(F.text == ATI_ACCOUNT_BUTTON)
async def start_ati_account_setup(
    message: Message,
    state: FSMContext,
) -> None:
    await state.clear()
    await state.set_state(AtiAccountSetup.login)
    await message.answer(ATI_ACCOUNT_INTRO_TEXT, reply_markup=ReplyKeyboardRemove())


@router.message(AtiAccountSetup.login)
async def process_ati_login(message: Message, state: FSMContext) -> None:
    if await _reject_menu_button_during_filter_setup(message):
        return

    login = _clean_optional_text(message.text)
    if login is None:
        await message.answer("Введите логин ATI.SU текстом.")
        return

    await state.update_data(ati_login=login)
    await state.set_state(AtiAccountSetup.password)
    await message.answer(ATI_ACCOUNT_PASSWORD_TEXT)


@router.message(AtiAccountSetup.password)
async def process_ati_password(
    message: Message,
    state: FSMContext,
    session_factory: async_sessionmaker[AsyncSession],
    credential_cipher: CredentialCipher,
    monitoring_service: MonitoringService,
) -> None:
    telegram_user_id = _telegram_user_id(message)
    if telegram_user_id is None:
        return

    password = message.text or ""
    if password.strip() == "":
        await message.answer("Пароль не должен быть пустым.")
        return

    data = await state.get_data()
    login = data.get("ati_login")
    if not isinstance(login, str) or login.strip() == "":
        await state.clear()
        await message.answer("Логин не найден. Запустите /ati_account заново.")
        return

    encrypted_password = credential_cipher.encrypt(password)
    async with session_factory() as session:
        repository = Repository(session)
        await repository.update_ati_credentials(
            telegram_user_id,
            login=login,
            encrypted_password=encrypted_password,
        )

    try:
        await message.delete()
    except Exception:
        logger.info("Could not delete ATI password message")

    try:
        await monitoring_service.validate_ati_login(telegram_user_id)
    except AtiLoginConfirmationRequired:
        await state.set_state(AtiAccountSetup.confirmation_code)
        await message.answer(ATI_ACCOUNT_CODE_TEXT)
        return
    except Exception:
        logger.exception("ATI login check failed for telegram_user_id=%s", telegram_user_id)
        await state.clear()
        await message.answer(
            ATI_ACCOUNT_LOGIN_CHECK_FAILED_TEXT,
            reply_markup=main_menu_keyboard(),
        )
        return

    await state.clear()
    await message.answer(ATI_ACCOUNT_SAVED_TEXT, reply_markup=main_menu_keyboard())


@router.message(AtiAccountSetup.confirmation_code)
async def process_ati_confirmation_code(
    message: Message,
    state: FSMContext,
    monitoring_service: MonitoringService,
) -> None:
    telegram_user_id = _telegram_user_id(message)
    if telegram_user_id is None:
        return

    code = _clean_optional_text(message.text)
    if code is None:
        await message.answer("Введите код подтверждения ATI.")
        return

    try:
        await monitoring_service.validate_ati_login(
            telegram_user_id,
            confirmation_code=code,
        )
    except Exception:
        logger.exception(
            "ATI confirmation code failed for telegram_user_id=%s",
            telegram_user_id,
        )
        await message.answer("ATI не принял код. Проверьте код и отправьте еще раз.")
        return

    await state.clear()
    await message.answer(ATI_ACCOUNT_SAVED_TEXT, reply_markup=main_menu_keyboard())


@router.message(Command("start_monitoring"))
@router.message(F.text == START_MONITORING_BUTTON)
async def start_monitoring(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
    monitoring_service: MonitoringService,
) -> None:
    telegram_user_id = _telegram_user_id(message)
    if telegram_user_id is None:
        return

    async with session_factory() as session:
        repository = Repository(session)
        user = await repository.get_or_create_user(telegram_user_id)
        if (
            getattr(monitoring_service.ati_client, "requires_user_credentials", False)
            and (not user.ati_login or not user.ati_password_encrypted)
        ):
            await message.answer(
                "Сначала сохраните ATI-аккаунт кнопкой «🔐 ATI аккаунт» или командой /ati_account.",
                reply_markup=main_menu_keyboard(),
            )
            return
        await repository.set_monitoring_enabled(telegram_user_id, True)

    await message.answer(
        "🔔 Уведомления включены. Теперь бот будет сам регулярно искать новые заявки.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("stop_monitoring"))
@router.message(F.text == STOP_MONITORING_BUTTON)
async def stop_monitoring(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    telegram_user_id = _telegram_user_id(message)
    if telegram_user_id is None:
        return

    async with session_factory() as session:
        repository = Repository(session)
        await repository.set_monitoring_enabled(telegram_user_id, False)

    await message.answer(
        "🔕 Уведомления выключены. Фоновые проверки больше не будут присылать вам заявки.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("check_now"))
@router.message(F.text == CHECK_NOW_BUTTON)
async def check_now(
    message: Message,
    monitoring_service: MonitoringService,
) -> None:
    telegram_user_id = _telegram_user_id(message)
    if telegram_user_id is None:
        return

    await message.answer(
        "Проверяю ATI.SU. Это может занять до минуты, потому что сайт открывается через браузер.",
        reply_markup=main_menu_keyboard(),
    )

    result = await monitoring_service.check_now_for_telegram_user(telegram_user_id)
    error_line = f"\nОшибка: {result.error_message}" if result.error_message else ""

    await message.answer(
        "Проверка выполнена.\n"
        f"Найдено заявок: {result.found_items}\n"
        f"Отправлено новых: {result.sent_items}\n"
        f"Пропущено дублей: {result.skipped_duplicates}"
        f"{error_line}",
        reply_markup=main_menu_keyboard(),
    )


@router.message()
async def fallback(message: Message) -> None:
    await message.answer(
        "Не понял команду. Используйте меню или /help.",
        reply_markup=main_menu_keyboard(),
    )


@router.errors()
async def errors_handler(event: ErrorEvent) -> bool:
    logger.exception("Unhandled bot update error", exc_info=event.exception)
    return True
