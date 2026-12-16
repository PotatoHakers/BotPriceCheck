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
                    text="🔄 Проверить цену", callback_data=f"watch:check:{subscription_id}"
                ),
                InlineKeyboardButton(
                    text="🗑 Удалить", callback_data=f"watch:delete:{subscription_id}"
                ),
                InlineKeyboardButton(
                    text="🎯 Изменить цель", callback_data=f"watch:edit:{subscription_id}"
                ),
            ]
        ]
    )


def watch_detail_keyboard(subscription_id: int, *, page: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔄 Проверить цену",
                    callback_data=f"watch:check:{subscription_id}:{page}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🗑 Удалить",
                    callback_data=f"watch:delete:{subscription_id}:{page}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🎯 Изменить цель",
                    callback_data=f"watch:edit:{subscription_id}:{page}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ Ко всем товарам", callback_data=f"menu:manage:page:{page}"
                )
            ],
        ]
    )


def watch_list_keyboard(*, page: int, page_count: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text="⚙️ Управление", callback_data=f"menu:manage:page:{page}"
            )
        ]
    ]
    navigation = []
    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                text="⬅️ Назад", callback_data=f"menu:list:page:{page - 1}"
            )
        )
    navigation.append(
        InlineKeyboardButton(
            text="🔄 Обновить", callback_data=f"menu:list:page:{page}"
        )
    )
    if page + 1 < page_count:
        navigation.append(
            InlineKeyboardButton(
                text="Далее ➡️", callback_data=f"menu:list:page:{page + 1}"
            )
        )
    if navigation:
        rows.append(navigation)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def watch_manage_keyboard(
    subscription_ids: list[int],
    *,
    page: int,
    page_count: int,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"⚙️ Управление · #{item_id}",
                callback_data=f"watch:open:{item_id}:{page}",
            )
        ]
        for item_id in subscription_ids
    ]
    navigation = []
    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                text="⬅️ Назад", callback_data=f"menu:manage:page:{page - 1}"
            )
        )
    navigation.append(
        InlineKeyboardButton(
            text="📋 К списку", callback_data=f"menu:list:page:{page}"
        )
    )
    if page + 1 < page_count:
        navigation.append(
            InlineKeyboardButton(
                text="Далее ➡️", callback_data=f"menu:manage:page:{page + 1}"
            )
        )
    rows.append(navigation)
    return InlineKeyboardMarkup(inline_keyboard=rows)
