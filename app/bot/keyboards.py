from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from app.bot.messages import (
    ATI_ACCOUNT_BUTTON,
    CHECK_NOW_BUTTON,
    HELP_BUTTON,
    MY_FILTERS_BUTTON,
    SET_FILTERS_BUTTON,
    START_MONITORING_BUTTON,
    STOP_MONITORING_BUTTON,
)


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=SET_FILTERS_BUTTON),
                KeyboardButton(text=MY_FILTERS_BUTTON),
            ],
            [
                KeyboardButton(text=START_MONITORING_BUTTON),
                KeyboardButton(text=STOP_MONITORING_BUTTON),
            ],
            [
                KeyboardButton(text=CHECK_NOW_BUTTON),
                KeyboardButton(text=ATI_ACCOUNT_BUTTON),
                KeyboardButton(text=HELP_BUTTON),
            ],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите действие",
    )
