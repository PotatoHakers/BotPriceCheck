from botpricecheck.config import Settings


def test_chrome_binary_accepts_documented_env_name() -> None:
    settings = Settings(CHROME_BINARY="/custom/chrome")
    assert settings.browser_binary == "/custom/chrome"


def test_chrome_binary_accepts_legacy_env_name() -> None:
    settings = Settings(BROWSER_BINARY="/custom/chrome")
    assert settings.browser_binary == "/custom/chrome"
