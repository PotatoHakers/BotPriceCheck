from botpricecheck.keyboards import watch_detail_keyboard, watch_list_keyboard


def test_watch_list_keyboard_has_one_management_button_per_product() -> None:
    keyboard = watch_list_keyboard([11, 12, 13], page=0, page_count=2)
    product_rows = keyboard.inline_keyboard[:-1]

    assert len(product_rows) == 3
    assert all(len(row) == 1 for row in product_rows)
    assert [row[0].callback_data for row in product_rows] == [
        "watch:open:11:0",
        "watch:open:12:0",
        "watch:open:13:0",
    ]
    assert keyboard.inline_keyboard[-1][-1].callback_data == "menu:list:page:1"


def test_detail_keyboard_contains_actions_for_one_product_and_back() -> None:
    keyboard = watch_detail_keyboard(12, page=2)
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    ]

    assert callbacks == [
        "watch:check:12",
        "watch:edit:12",
        "watch:delete:12",
        "menu:list:page:2",
    ]


def test_single_page_keyboard_has_refresh_action() -> None:
    keyboard = watch_list_keyboard([5], page=0, page_count=1)
    assert keyboard.inline_keyboard[-1][0].callback_data == "menu:list"
