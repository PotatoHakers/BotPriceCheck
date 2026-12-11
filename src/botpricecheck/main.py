import asyncio
import logging

from aiogram import Bot, Dispatcher
from sqlalchemy import text

from botpricecheck.bot import router
from botpricecheck.config import get_settings
from botpricecheck.database import create_database_engine, create_session_factory


async def main() -> None:
    settings = get_settings()
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is missing. Copy .env.example to .env and set BOT_TOKEN.")

    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger(__name__)
    engine = create_database_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    bot = Bot(token=settings.bot_token)
    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    dispatcher["session_factory"] = session_factory

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        logger.info("Database connection established; starting Telegram polling.")
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
