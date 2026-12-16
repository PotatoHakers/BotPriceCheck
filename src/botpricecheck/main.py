import asyncio
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher
from alembic import command
from alembic.config import Config
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import text

from botpricecheck.browser import SeleniumBrowser, build_browser_registry
from botpricecheck.bot import register_bot_commands, router, send_daily_summary
from botpricecheck.config import get_settings
from botpricecheck.database import create_database_engine, create_session_factory
from botpricecheck.notifications import run_notification_worker
from botpricecheck.worker import run_worker


def upgrade_database_schema() -> None:
    """Apply pending Alembic migrations before the bot starts accepting updates."""
    project_root = Path(__file__).resolve().parents[2]
    alembic_config = Config(str(project_root / "alembic.ini"))
    command.upgrade(alembic_config, "head")


async def main() -> None:
    settings = get_settings()
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is missing. Copy .env.example to .env and set BOT_TOKEN.")

    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger(__name__)
    await asyncio.to_thread(upgrade_database_schema)
    engine = create_database_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    bot = Bot(token=settings.bot_token)
    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    dispatcher["session_factory"] = session_factory
    dispatcher["price_worker_enabled"] = False

    background_tasks: list[asyncio.Task] = []
    browser: SeleniumBrowser | None = None
    scheduler = AsyncIOScheduler()

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

        await register_bot_commands(bot)
        background_tasks.append(
            asyncio.create_task(
                run_notification_worker(bot, session_factory),
                name="telegram-notification-worker",
            )
        )

        try:
            browser = SeleniumBrowser(
                headless=settings.browser_headless,
                page_load_timeout=settings.browser_page_load_timeout,
                min_request_interval=settings.browser_min_request_interval,
                browser_binary=settings.browser_binary,
            )
            await browser.start()
            registry = build_browser_registry(browser)
            dispatcher["price_worker_enabled"] = True
            background_tasks.append(
                asyncio.create_task(
                    run_worker(session_factory, registry, bot=bot),
                    name="marketplace-price-worker",
                )
            )
            logger.info("Chrome browser started; price monitoring is enabled.")
        except Exception:
            logger.exception(
                "Chrome could not start. The Telegram bot will remain available, "
                "but automatic price checks are paused."
            )
            if browser is not None:
                await browser.close()
                browser = None

        scheduler.add_job(
            send_daily_summary,
            trigger="cron",
            hour=19,
            minute=0,
            args=[bot, session_factory],
            id="daily-price-summary",
            replace_existing=True,
            misfire_grace_time=3600,
        )
        scheduler.start()

        logger.info("Database connected; starting Telegram polling.")
        await dispatcher.start_polling(bot)
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)
        for task in background_tasks:
            task.cancel()
        if background_tasks:
            await asyncio.gather(*background_tasks, return_exceptions=True)
        try:
            if browser is not None:
                await browser.close()
        finally:
            try:
                await bot.session.close()
            finally:
                await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
