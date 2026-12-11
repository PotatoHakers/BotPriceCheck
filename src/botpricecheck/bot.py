from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

router = Router(name="main")


@router.message(CommandStart())
async def command_start(message: Message) -> None:
    await message.answer(
        "Привет! Это BotPriceCheck 2.0.\n"
        "Новая основа приложения готова. Интеграции маркетплейсов будут подключаться отдельно."
    )
