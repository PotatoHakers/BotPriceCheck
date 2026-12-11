# BotPriceCheck 2.0

A modular Telegram price tracker. This branch establishes the application foundation; marketplace connectors are added only when an official API, partner feed, or other permitted source is available.

## Stack

- Python 3.12+
- aiogram 3
- PostgreSQL
- SQLAlchemy 2 async
- Alembic
- pytest and Ruff

## Local setup (Git Bash)

1. Copy the example settings and edit the local file:

       cp .env.example .env

   Set BOT_TOKEN in .env. Never commit the real file.

2. Start PostgreSQL:

       docker compose up -d db

3. Create a virtual environment and install:

       py -3 -m venv .venv
       source .venv/Scripts/activate
       python -m pip install -e ".[dev]"

4. Run migrations and the bot:

       alembic upgrade head
       python -m botpricecheck.main

For local execution, DATABASE_URL should point to localhost. The Compose application container uses the Docker service name db.

## Docker

After setting BOT_TOKEN in .env:

       docker compose up --build -d
       docker compose logs -f app

## Quality checks

       pytest
       ruff check .

## Current scope

The initial schema includes users, normalized products, marketplace listings, price observations and user subscriptions. The adapter contract is marketplace-neutral. No live Ozon, Wildberries or Onliner scraper is enabled by default.

Automated access must use an official API, partner integration or data feed whose terms allow the intended use. The project does not disguise automated traffic or bypass anti-bot controls.

## Security

- Never commit .env, database files, API keys or bot tokens.
- Rotate any credential that has ever been exposed.
- Use official APIs, partner integrations or permitted data feeds and obey their rate limits.
