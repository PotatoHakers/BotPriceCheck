# BotPriceCheck 2.0

A modular Telegram price tracker. Development is performed directly in GitHub on the `refactor/v2` branch; GitHub Actions runs lint, tests and PostgreSQL migrations for each update.

## Stack

- Python 3.12+
- aiogram 3
- SQLite (local `tracker.db` file)
- SQLAlchemy 2 async over a local SQLite file
- Alembic
- pytest and Ruff

## Architecture

- `bot.py` — Telegram commands and callbacks.
- `services.py` — application use cases.
- `repositories.py` — database access.
- `database.py` — SQLAlchemy models and async sessions.
- `marketplace_urls.py` — strict URL recognition for supported stores.
- `adapters.py` — marketplace access error handling and adapter registry.
- `browser.py` — one reusable, ordinary Chrome session and product metadata parser.
- `worker.py` — scheduled price checks, retries and recovery of interrupted jobs.
- `notifications.py` — durable Telegram notification outbox with retries and recovery.
- `migrations/` — versioned PostgreSQL schema.

The local SQLite database separates listings, per-user subscriptions, immutable price observations, scheduled checks and notification events. SQLite runs without a separate database server.

## Telegram commands

- `/start` — open the main menu.
- `/add HTTPS_URL [TARGET_PRICE]` — save a listing and optional target price.
- `/list` — list active subscriptions.
- `/del ID` — deactivate a subscription.
- `/help` — show command help.

Adding a listing validates its marketplace domain, saves the listing and subscription transactionally, and enqueues a check job. The Telegram notification worker is started with the bot. Price checks start only when a permitted provider is registered; with no provider configured, queued price checks remain pending rather than sending misleading failure alerts.

## CI checks

GitHub Actions runs on pushes to `master` and `refactor/v2`, and on pull requests. It installs the application, runs Ruff, applies all Alembic migrations to a temporary SQLite database, and runs pytest.

See the [Actions tab](https://github.com/PotatoHakers/BotPriceCheck/actions) for the current result.

## Marketplace access policy

No live scraper is enabled by default. Ozon Seller API is intended for seller-account operations; Ozon describes its Statistics API as a data service for independent analytics and directs commercial access requests to its data team. Wildberries Prices and Discounts API returns a seller’s own product data. Onliner B2B API is intended for shops and importers. These APIs do not automatically authorize tracking arbitrary third-party listings. At present, this branch has no live marketplace provider registered; `/add` saves the watch and queues its first check, but price polling remains inactive until an authorized data provider is configured. Connectors must use APIs, partner integrations or feeds whose terms explicitly allow the intended monitoring use. The project does not disguise automated traffic or bypass anti-bot controls. Ozon's developer guidance explicitly rejects automated parsing of its retail site and browser-facing APIs outside approved public API access. No Ozon page scraper or browser automation will be added. See [Ozon guidance on preventing API blocks](https://dev.ozon.ru/start/298-Seller-API-kak-izbezhat-blokirovok).\n\nProvider references: [Ozon Seller API](https://docs.ozon.ru/global/en/api/intro/), [Ozon Statistics API access](https://dev.ozon.ru/news/256-Novyi-API-dlia-polucheniia-dannykh-Statistics-API/), [Wildberries API](https://dev.wildberries.ru/docs/openapi/item-management), [Onliner B2B API](https://github.com/onlinerby/onliner-b2b-api).

## Secrets

The repository contains only `.env.example`. A real `.env`, Telegram token, database dump or other credentials must never be committed. Rotate any credential that has been exposed.
