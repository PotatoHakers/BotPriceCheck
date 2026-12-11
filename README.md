# BotPriceCheck 2.0

A modular Telegram price tracker. Development is performed directly in GitHub on the `refactor/v2` branch; GitHub Actions runs lint, tests and PostgreSQL migrations for each update.

## Stack

- Python 3.12+
- aiogram 3
- PostgreSQL
- SQLAlchemy 2 async
- Alembic
- pytest and Ruff

## Architecture

- `bot.py` — Telegram commands and callbacks.
- `services.py` — application use cases.
- `repositories.py` — database access.
- `database.py` — SQLAlchemy models and async sessions.
- `marketplace_urls.py` — strict URL recognition for supported stores.
- `adapters.py` — common contract for marketplace data providers.
- `migrations/` — versioned PostgreSQL schema.

The schema separates normalized products from marketplace listings, stores immutable price observations, maintains subscriptions, and has durable check-job and notification-outbox tables.

## Telegram commands

- `/start` — open the main menu.
- `/add HTTPS_URL [TARGET_PRICE]` — save a listing and optional target price.
- `/list` — list active subscriptions.
- `/del ID` — deactivate a subscription.
- `/help` — show command help.

Adding a listing validates its marketplace domain, saves the listing and subscription transactionally, and enqueues a check job. A background worker and live marketplace data providers are separate upcoming components; until they are configured, a saved listing will not receive an automatically refreshed price.

## CI checks

GitHub Actions runs on pushes to `master` and `refactor/v2`, and on pull requests. It installs the application, runs Ruff, starts PostgreSQL, applies all Alembic migrations, and runs pytest.

See the [Actions tab](https://github.com/PotatoHakers/BotPriceCheck/actions) for the current result.

## Marketplace access policy

No live scraper is enabled by default. Ozon, Wildberries and Onliner connectors must use official APIs, partner integrations or other data feeds whose terms explicitly allow the intended price-monitoring use. The project does not disguise automated traffic or bypass anti-bot controls.

## Secrets

The repository contains only `.env.example`. A real `.env`, Telegram token, database dump or other credentials must never be committed. Rotate any credential that has been exposed.
