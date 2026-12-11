from botpricecheck.notifications import NotificationPayload, format_notification


def test_format_notification_includes_prices_and_product_link() -> None:
    payload = NotificationPayload(
        event_id=7,
        telegram_id=123,
        title="Wireless headphones",
        url="https://catalog.onliner.by/headphones/example",
        price="89.90",
        target_price="100.00",
        currency="BYN",
    )

    message = format_notification(payload)

    assert "Wireless headphones" in message
    assert "89.90 BYN" in message
    assert "100.00 BYN" in message
    assert payload.url in message
