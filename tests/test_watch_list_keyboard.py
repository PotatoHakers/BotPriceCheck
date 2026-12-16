from botpricecheck.keyboards import (
    watch_detail_keyboard,
    watch_list_keyboard,
    watch_manage_keyboard,
)


def test_watch_list_keyboard_has_only_one_management_entry_button() -> None:
    keyboard = watch_list_keyboard(page=0, page_count=2)

    assert keyboard.inline_keyboard[0][0].text == "⚙️ Управление"
    assert keyboard.inline_keyboard[0][0].callback_data == "menu:manage:page:0"
    assert all(
        button.callback_data != "watch:open:11:0"
        for row in keyboard.inline_keyboard
        for button in row
    )
    assert keyboard.inline_keyboard[-1][-1].callback_data == "menu:list:page:1"


def test_manage_keyboard_has_one_button_for_each_product() -> None:
    keyboard = watch_manage_keyboard([11, 12, 13], page=1, page_count=3)
    product_rows = keyboard.inline_keyboard[:-1]

    assert len(product_rows) == 3
    assert all(len(row) == 1 for row in product_rows)
    assert [row[0].callback_data for row in product_rows] == [
        "watch:open:11:1",
        "watch:open:12:1",
        "watch:open:13:1",
    ]
    assert keyboard.inline_keyboard[-1][1].callback_data == "menu:list:page:1"


def test_detail_keyboard_contains_three_product_actions_and_back() -> None:
    keyboard = watch_detail_keyboard(12, page=2)
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    ]

    assert callbacks == [
        "watch:check:12:2",
        "watch:delete:12:2",
        "watch:edit:12:2",
        "menu:manage:page:2",
    ]


def test_single_page_list_contains_only_the_management_button() -> None:
    keyboard = watch_list_keyboard(page=0, page_count=1)
    assert len(keyboard.inline_keyboard) == 1
    assert len(keyboard.inline_keyboard[0]) == 1
    assert keyboard.inline_keyboard[0][0].callback_data == "menu:manage:page:0"
