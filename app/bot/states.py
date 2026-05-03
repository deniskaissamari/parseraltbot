from aiogram.fsm.state import State, StatesGroup


class FilterSetup(StatesGroup):
    from_city = State()
    to_city = State()
    min_price = State()
    max_weight = State()
    loading_date = State()
    loading_type = State()


class AtiAccountSetup(StatesGroup):
    login = State()
    password = State()
    confirmation_code = State()
