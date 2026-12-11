from decimal import Decimal, InvalidOperation

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from botpricecheck.keyboards import main_menu_keyboard
from botpricecheck.marketplace_urls import parse_listing_url
from botpricecheck.services import add_watch, delete_watch, list_watches

router = Router(name="main")


def _format_price(value: Decimal | None, currency: str) -> str:
    if value is None:
        return "ещё не проверялась"
    return f"{value:.2f} {currency}"


@router.message(CommandStart())
async def command_start(message: Message) -> None:
    await message.answer(
        "👋 Добро пожаловать в BotPriceCheck 2.0!\n\n"
        "Здесь можно собирать товары из разных магазинов и настраивать целевые цены.\n"
        "Добавление ссылки уже работает; получение цен подключим отдельными разрешёнными "
        "интеграциями.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("help"))
async def command_help(message: Message) -> None:
    await message.answer(
        "Команды:\n"
        "/add HTTPS-ссылка [целевая_цена] — добавить товар\n"
        "/list — показать мои товары\n"
        "/del ID — отключить отслеживание\n\n"
        "Целевая цена необязательна. Валюта определяется по магазину."
    )


@router.callback_query(F.data == "menu:add")
async def menu_add(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "Отправь команду:\n/add HTTPS-ссылка [целевая_цена]\n\n"
            "Например: /add https://catalog.onliner.by/... 250"
        )


@router.callback_query(F.data == "menu:list")
async def menu_list(
    callback: CallbackQuery,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await callback.answer()
    if callback.from_user is None or callback.message is None:
        return
    async with session_factory() as session:
        watches = await list_watches(session, callback.from_user.id)
    await _send_watches(callback.message, watches)


@router.callback_query(F.data == "menu:help")
async def menu_help(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message:
        await command_help(callback.message)


@router.message(Command("add"))
async def command_add(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if message.from_user is None or not message.text:
        return

    parts = message.text.split(maxsplit=2)
    if len(parts) < 2:
        await message.answer("Формат: /add HTTPS-ссылка [целевая_цена]")
        return

    try:
        parsed_url = parse_listing_url(parts[1])
        target_price = None
        if len(parts) == 3:
            target_price = Decimal(parts[2].replace(",", "."))
            if not target_price.is_finite() or target_price <= 0:
                raise ValueError("Целевая цена должна быть положительным числом.")
    except (ValueError, InvalidOperation) as exc:
        await message.answer(f"Не удалось добавить товар: {exc}")
        return

    async with session_factory() as session:
        result = await add_watch(
            session,
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            parsed_url=parsed_url,
            target_price=target_price,
        )

    if result.created:
        await message.answer(
            "✅ Товар добавлен в список.\n"
            f"Магазин: {result.marketplace}\n"
            f"Название по ссылке: {result.title}\n"
            f"Цель: {_format_price(target_price, result.currency)}\n\n"
            "Ссылка сохранена, задача проверки поставлена в очередь. "
            "Автоматическое получение цен включится после подключения разрешённого "
            "источника данных для этого магазина."
        )
    else:
        await message.answer("Этот товар уже есть в твоём списке.")


@router.message(Command("list"))
async def command_list(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if message.from_user is None:
        return
    async with session_factory() as session:
        watches = await list_watches(session, message.from_user.id)
    await _send_watches(message, watches)


async def _send_watches(message: Message, watches: list[dict]) -> None:
    if not watches:
        await message.answer("Список пока пуст. Добавь товар командой /add.")
        return

    lines = ["📋 Твои товары:"]
    for item in watches:
        target = _format_price(item["target_price"], item["currency"])
        last = _format_price(item["last_price"], item["currency"])
        lines.append(
            f"\n#{item['id']} · {item['title']}\n"
            f"Магазин: {item['marketplace']}\n"
            f"Последняя цена: {last}\n"
            f"Целевая цена: {target}\n"
            f"{item['url']}"
        )
    await message.answer("\n".join(lines), disable_web_page_preview=True)


@router.message(Command("del"))
async def command_delete(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if message.from_user is None or not message.text:
        return
    parts = message.text.split(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /del ID")
        return

    async with session_factory() as session:
        deleted = await delete_watch(
            session,
            telegram_id=message.from_user.id,
            subscription_id=int(parts[1]),
        )
    await message.answer(
        "Отслеживание отключено." if deleted else "Товар с таким ID не найден."
    )
