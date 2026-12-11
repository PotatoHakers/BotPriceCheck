from botpricecheck.keyboards import watch_list_keyboard


def test_watch_list_keyboard_adds_pagination_controls() -> None:
    keyboard = watch_list_keyboard([11, 12, 13], page=0, page_count=2)
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    ]

    assert "watch:check:11" in callbacks
    assert "watch:edit:12" in callbacks
    assert "watch:delete:13" in callbacks
    assert "menu:list:page:1" in callbacks
    assert "menu:list:page:-1" not in callbacks


def test_single_page_keyboard_has_refresh_action() -> None:
    keyboard = watch_list_keyboard([5], page=0, page_count=1)
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    ]

    assert callbacks[-1] == "menu:list"
