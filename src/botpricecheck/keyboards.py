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


def watch_list_keyboard(
    subscription_ids: list[int],
    *,
    page: int,
    page_count: int,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text=f"🔄 {item_id}", callback_data=f"watch:check:{item_id}"),
            InlineKeyboardButton(text=f"🎯 {item_id}", callback_data=f"watch:edit:{item_id}"),
            InlineKeyboardButton(text=f"🗑 {item_id}", callback_data=f"watch:delete:{item_id}"),
        ]
        for item_id in subscription_ids
    ]
    navigation = []
    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                text="⬅️ Назад", callback_data=f"menu:list:page:{page - 1}"
            )
        )
    if not navigation:
        navigation.append(
            InlineKeyboardButton(text="🔄 Обновить список", callback_data="menu:list")
        )
    if page + 1 < page_count:
        navigation.append(
            InlineKeyboardButton(
                text="Далее ➡️", callback_data=f"menu:list:page:{page + 1}"
            )
        )
    rows.append(navigation)
    return InlineKeyboardMarkup(inline_keyboard=rows)
