from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="➕ Добавить товар", callback_data="menu:add"),
                InlineKeyboardButton(text="📋 Мои товары", callback_data="menu:list"),
            ],
            [
                InlineKeyboardButton(text="🔄 Проверить цены", callback_data="menu:check"),
                InlineKeyboardButton(text="ℹ️ Помощь", callback_data="menu:help"),
            ],
        ]
    )


def watch_actions_keyboard(subscription_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 Проверить", callback_data=f"watch:check:{subscription_id}"
                ),
                InlineKeyboardButton(
                    text="🎯 Изменить цель", callback_data=f"watch:edit:{subscription_id}"
                ),
                InlineKeyboardButton(
                    text="🗑 Удалить", callback_data=f"watch:delete:{subscription_id}"
                ),
            ]
        ]
    )
