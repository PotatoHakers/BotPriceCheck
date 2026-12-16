import html
import logging
import re
from decimal import Decimal, InvalidOperation

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import Command, CommandStart
from aiogram.types import BotCommand, CallbackQuery, ForceReply, Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from botpricecheck.keyboards import (
    main_menu_keyboard,
    watch_actions_keyboard,
    watch_detail_keyboard,
    watch_list_keyboard,
    watch_manage_keyboard,
)
from botpricecheck.marketplace_urls import parse_listing_url
from botpricecheck.services import (
    add_watch,
    delete_watch,
    get_price_trends,
    list_user_ids_with_watches,
    list_watches,
    request_price_check,
    update_watch_target,
)

logger = logging.getLogger(__name__)
router = Router(name="main")
WATCH_PAGE_SIZE = 5


class EditTargetState(StatesGroup):
    waiting_for_price = State()


def _format_price(value: Decimal | None, currency: str) -> str:
    if value is None:
        return "пока нет замеров"
    return f"{value:,.2f} {currency}".replace(",", " ")


def _parse_target_price(raw_value: str) -> Decimal | None:
    if raw_value.lower() in {"-", "off", "нет", "выкл"}:
        return None
    try:
        value = Decimal(raw_value.replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError("целевая цена должна быть числом или словом off") from exc
    if not value.is_finite() or value <= 0:
        raise ValueError("целевая цена должна быть больше нуля")
    return value


async def _build_watch_cards(
    session: AsyncSession,
    telegram_id: int,
) -> list[tuple[str, int]]:
    watches = await list_watches(session, telegram_id)
    trends = await get_price_trends(
        session, [item["listing_id"] for item in watches]
    )
    cards: list[tuple[str, int]] = []
    for item in watches:
        daily, weekly = trends[item["listing_id"]]
        title = html.escape(str(item["title"]))
        url = html.escape(str(item["url"]), quote=True)
        target = (
            _format_price(item["target_price"], item["currency"])
            if item["target_price"] is not None
            else "не задана"
        )
        current = _format_price(item["last_price"], item["currency"])
        text = (
            f"📦 <b>#{item['id']} · <a href=\"{url}\">{title}</a></b>\n"
            f"🏪 Магазин: {html.escape(str(item['marketplace']))}\n"
            f"💰 Текущая цена: <b>{html.escape(current)}</b>\n"
            f"🎯 Целевая цена: {html.escape(target)}\n"
            f"⏱ За сутки: {html.escape(daily.summary)}\n"
            f"📅 За 7 дней: {html.escape(weekly.summary)}"
        )
        cards.append((text, item["id"]))
    return cards


async def _render_watch_page(
    session_factory: async_sessionmaker[AsyncSession],
    telegram_id: int,
    page: int = 0,
):
    async with session_factory() as session:
        cards = await _build_watch_cards(session, telegram_id)

    if not cards:
        return (
            "📭 <b>Список пока пуст.</b>\nДобавь первый товар через меню ниже.",
            main_menu_keyboard(),
            0,
        )

    page_count = (len(cards) + WATCH_PAGE_SIZE - 1) // WATCH_PAGE_SIZE
    page = max(0, min(page, page_count - 1))
    start = page * WATCH_PAGE_SIZE
    visible_cards = cards[start : start + WATCH_PAGE_SIZE]
    header = (
        f"📋 <b>Твои товары · {len(cards)}</b>\n"
        f"<i>Страница {page + 1} из {page_count}</i>\n\n"
    )
    body = "\n\n".join(text for text, _ in visible_cards)
    keyboard = watch_list_keyboard(page=page, page_count=page_count)
    return header + body, keyboard, len(cards)


async def _render_watch_manage_page(
    session_factory: async_sessionmaker[AsyncSession],
    telegram_id: int,
    page: int = 0,
):
    async with session_factory() as session:
        cards = await _build_watch_cards(session, telegram_id)

    if not cards:
        return (
            "📭 <b>Список пока пуст.</b>\\nДобавь первый товар через меню ниже.",
            main_menu_keyboard(),
        )

    page_count = (len(cards) + WATCH_PAGE_SIZE - 1) // WATCH_PAGE_SIZE
    page = max(0, min(page, page_count - 1))
    start = page * WATCH_PAGE_SIZE
    visible_cards = cards[start : start + WATCH_PAGE_SIZE]
    text = (
        f"⚙️ <b>Выбери товар для управления · {len(cards)}</b>\\n"
        f"<i>Страница {page + 1} из {page_count}</i>"
    )
    keyboard = watch_manage_keyboard(
        [subscription_id for _, subscription_id in visible_cards],
        page=page,
        page_count=page_count,
    )
    return text, keyboard


async def _send_watches(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
    telegram_id: int,
    *,
    page: int = 0,
) -> None:
    text, keyboard, _ = await _render_watch_page(
        session_factory, telegram_id, page
    )
    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )


async def send_daily_summary(
    bot,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Send an evening digest using the computer's local timezone."""
    async with session_factory() as session:
        user_ids = await list_user_ids_with_watches(session)

    for telegram_id in user_ids:
        try:
            async with session_factory() as session:
                cards = await _build_watch_cards(session, telegram_id)
            if not cards:
                continue
            await bot.send_message(
                telegram_id,
                f"📊 <b>Вечерняя сводка</b> · товаров: {len(cards)}",
                parse_mode="HTML",
            )
            for text, subscription_id in cards:
                await bot.send_message(
                    telegram_id,
                    text,
                    parse_mode="HTML",
                    reply_markup=watch_actions_keyboard(subscription_id),
                    disable_web_page_preview=True,
                )
        except Exception:
            logger.exception("Could not send daily summary to Telegram user %s", telegram_id)


@router.message(CommandStart())
async def command_start(message: Message) -> None:
    await message.answer(
        "👋 <b>BotPriceCheck запущен</b>\n\n"
        "Добавляй товары с Ozon, задавай желаемую цену и получай уведомления, "
        "когда она будет достигнута. Просто отправь ссылку на товар отдельным сообщением.\n\n"
        "Выбери действие в меню ниже.",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("help"))
async def command_help(message: Message) -> None:
    await message.answer(
        "<b>Команды BotPriceCheck</b>\n\n"
        "Отправь ссылку на товар Ozon отдельным сообщением или используй /add URL [ЦЕНА] [НАЗВАНИЕ].\n"
        "/list — товары и динамика цен\n"
        "/check — проверить все товары сейчас\n"
        "/edit ID ЦЕНА — изменить целевую цену\n"
        "/edit ID off — отключить уведомления о целевой цене\n"
        "/del ID — удалить товар из отслеживания\n\n"
        "Можно также пользоваться кнопками под каждым товаром.",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(),
    )


@router.callback_query(F.data == "menu:add")
async def menu_add(callback: CallbackQuery) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "Просто отправь сюда ссылку на товар Ozon отдельным сообщением — без команды /add.\n\n"
            "Или используй: <code>/add HTTPS-ссылка [целевая_цена] [название]</code>\n"
            "Например: <code>/add https://www.ozon.ru/product/example-123/ 15000 Телевизор</code>",
            parse_mode="HTML",
        )


@router.callback_query(F.data == "menu:list")
async def menu_list(
    callback: CallbackQuery,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await callback.answer()
    if callback.from_user is not None and isinstance(callback.message, Message):
        await _send_watches(callback.message, session_factory, callback.from_user.id)


@router.callback_query(F.data.startswith("menu:list:page:"))
async def menu_list_page(
    callback: CallbackQuery,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if callback.from_user is None or not isinstance(callback.message, Message):
        await callback.answer()
        return
    try:
        page = int((callback.data or "").rsplit(":", 1)[1])
        if page < 0:
            raise ValueError
    except ValueError:
        await callback.answer("Некорректная страница.", show_alert=True)
        return
    text, keyboard, _ = await _render_watch_page(
        session_factory, callback.from_user.id, page
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("menu:manage:page:"))
async def menu_manage_page(
    callback: CallbackQuery,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if callback.from_user is None or not isinstance(callback.message, Message):
        await callback.answer()
        return
    try:
        page = int((callback.data or "").rsplit(":", 1)[1])
        if page < 0:
            raise ValueError
    except ValueError:
        await callback.answer("Некорректная страница.", show_alert=True)
        return
    text, keyboard = await _render_watch_manage_page(
        session_factory, callback.from_user.id, page
    )
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )
    await callback.answer()


@router.callback_query(F.data == "menu:check")
async def menu_check(
    callback: CallbackQuery,
    session_factory: async_sessionmaker[AsyncSession],
    price_worker_enabled: bool,
) -> None:
    if not price_worker_enabled:
        await callback.answer(
            "Проверка недоступна: Chrome не запустился.",
            show_alert=True,
        )
        return
    if callback.from_user is None:
        await callback.answer()
        return
    async with session_factory() as session:
        result = await request_price_check(session, telegram_id=callback.from_user.id)
    if result.queued:
        text = f"🔄 Запустил проверку для {result.queued} товаров."
        if result.deferred:
            text += f" Ещё {result.deferred} на паузе из-за ограничения Ozon."
        await callback.answer("Проверка запущена.")
        if isinstance(callback.message, Message):
            await callback.message.answer(text)
    elif result.deferred:
        await callback.answer(
            "Ozon временно ограничил доступ. Проверка отложена до окончания паузы.",
            show_alert=True,
        )
    else:
        await callback.answer("Список пуст.")


@router.callback_query(F.data == "menu:help")
async def menu_help(callback: CallbackQuery) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await command_help(callback.message)


@router.callback_query(F.data.startswith("watch:"))
async def watch_action(
    callback: CallbackQuery,
    session_factory: async_sessionmaker[AsyncSession],
    state: FSMContext,
    price_worker_enabled: bool,
) -> None:
    if callback.from_user is None or not isinstance(callback.message, Message):
        await callback.answer()
        return
    parts = (callback.data or "").split(":")

    if len(parts) == 4 and parts[1] == "open" and parts[2].isdigit() and parts[3].isdigit():
        subscription_id = int(parts[2])
        page = int(parts[3])
        async with session_factory() as session:
            cards = await _build_watch_cards(session, callback.from_user.id)
        card = next((text for text, item_id in cards if item_id == subscription_id), None)
        if card is None:
            await callback.answer("Товар не найден.", show_alert=True)
            return
        await callback.message.edit_text(
            f"{card}\n\n<b>Управление товаром</b>",
            parse_mode="HTML",
            reply_markup=watch_detail_keyboard(subscription_id, page=page),
            disable_web_page_preview=True,
        )
        await callback.answer()
        return

    if (
        len(parts) not in {3, 4}
        or not parts[2].isdigit()
        or (len(parts) == 4 and not parts[3].isdigit())
    ):
        await callback.answer("Некорректное действие.", show_alert=True)
        return
    action, subscription_id = parts[1], int(parts[2])
    page = int(parts[3]) if len(parts) == 4 else 0

    if action == "check":
        if not price_worker_enabled:
            await callback.answer(
                "Проверка недоступна: Chrome не запустился. Проверь окно запуска бота.",
                show_alert=True,
            )
            return
        async with session_factory() as session:
            result = await request_price_check(
                session,
                telegram_id=callback.from_user.id,
                subscription_id=subscription_id,
            )
        if result.queued:
            await callback.answer("Проверка запущена.")
            await callback.message.answer(
                f"🔄 Запустил проверку для {result.queued} товаров."
            )
        elif result.deferred:
            await callback.answer(
                "Ozon временно ограничил доступ. Повтор будет после паузы.",
                show_alert=True,
            )
        else:
            await callback.answer("Товар не найден.", show_alert=True)
        return

    if action == "edit":
        async with session_factory() as session:
            owned_watches = await list_watches(session, callback.from_user.id)
        if not any(item["id"] == subscription_id for item in owned_watches):
            await callback.answer("Товар не найден.", show_alert=True)
            return
        await state.set_state(EditTargetState.waiting_for_price)
        await state.update_data(subscription_id=subscription_id)
        await callback.answer()
        await callback.message.answer(
            "🎯 Отправь новую целевую цену одним сообщением.\n"
            "Например: <code>14990</code>\n"
            "Чтобы отключить уведомления о цели, отправь <code>off</code>.",
            parse_mode="HTML",
            reply_markup=ForceReply(
                selective=True,
                input_field_placeholder="Новая цена или off",
            ),
        )
        return

    if action == "delete":
        async with session_factory() as session:
            deleted = await delete_watch(
                session,
                telegram_id=callback.from_user.id,
                subscription_id=subscription_id,
            )
        if not deleted:
            await callback.answer("Товар не найден.")
            return
        text, keyboard = await _render_watch_manage_page(
            session_factory, callback.from_user.id, page
        )
        await callback.message.edit_text(
            text,
            parse_mode="HTML",
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
        await callback.answer("Товар удалён из отслеживания.")
        return

    await callback.answer("Неизвестное действие.", show_alert=True)


async def _add_watch_from_url(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    raw_url: str,
    target_price: Decimal | None = None,
    custom_title: str | None = None,
) -> None:
    if message.from_user is None:
        return
    try:
        parsed_url = parse_listing_url(raw_url)
    except ValueError as exc:
        await message.answer(f"Не удалось добавить товар: {html.escape(str(exc))}")
        return

    async with session_factory() as session:
        result = await add_watch(
            session,
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            parsed_url=parsed_url,
            target_price=target_price,
            display_name=custom_title.strip()[:500] if custom_title else None,
        )

    if result.created:
        target = (
            _format_price(target_price, result.currency)
            if target_price is not None
            else "не задана"
        )
        await message.answer(
            "✅ <b>Товар добавлен</b>\n"
            f"📦 {html.escape(result.title)}\n"
            "🏪 Ozon\n"
            f"🎯 Цель: {html.escape(target)}\n\n"
            "Первая проверка поставлена в очередь.",
            parse_mode="HTML",
            reply_markup=watch_actions_keyboard(result.subscription_id),
        )
    else:
        await message.answer(
            f"Этот товар уже отслеживается под ID {result.subscription_id}. "
            f"Изменить цель можно командой /edit {result.subscription_id} ЦЕНА."
        )


@router.message(Command("add"))
async def command_add(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if message.from_user is None or not message.text:
        return

    parts = message.text.split(maxsplit=3)
    if len(parts) < 2:
        await message.answer("Формат: /add HTTPS-ссылка [целевая_цена] [название]")
        return

    target_price: Decimal | None = None
    custom_title: str | None = None
    try:
        if len(parts) == 3:
            try:
                target_price = _parse_target_price(parts[2])
            except ValueError:
                custom_title = parts[2]
        elif len(parts) == 4:
            target_price = _parse_target_price(parts[2])
            custom_title = parts[3]
    except ValueError as exc:
        await message.answer(f"Не удалось добавить товар: {html.escape(str(exc))}")
        return

    await _add_watch_from_url(
        message,
        session_factory,
        raw_url=parts[1],
        target_price=target_price,
        custom_title=custom_title,
    )


@router.message(Command("list"))
async def command_list(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if message.from_user is not None:
        await _send_watches(message, session_factory, message.from_user.id)


@router.message(Command("check"))
async def command_check(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
    price_worker_enabled: bool,
) -> None:
    if not price_worker_enabled:
        await message.answer(
            "⚠️ Проверка сейчас недоступна: Google Chrome не запустился, поэтому "
            "цены не проверяются. Посмотри ошибку запуска Chrome в окне бота."
        )
        return
    if message.from_user is None:
        return
    async with session_factory() as session:
        result = await request_price_check(session, telegram_id=message.from_user.id)
    if result.queued:
        text = f"🔄 Запустил проверку для {result.queued} товаров."
        if result.deferred:
            text += f" Ещё {result.deferred} на паузе из-за ограничения Ozon."
        await message.answer(text)
    elif result.deferred:
        await message.answer(
            "⏸ Ozon временно ограничил доступ к странице. "
            "Проверка отложена, автоматический повтор будет после паузы."
        )
    else:
        await message.answer("📭 Список пуст. Сначала добавь товар командой /add.")


@router.message(Command("cancel"), EditTargetState.waiting_for_price)
async def cancel_target_edit(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Изменение целевой цены отменено.")


@router.message(EditTargetState.waiting_for_price)
async def finish_target_edit(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
    state: FSMContext,
) -> None:
    if message.from_user is None or not message.text:
        return
    data = await state.get_data()
    subscription_id = data.get("subscription_id")
    if not isinstance(subscription_id, int):
        await state.clear()
        await message.answer("Не удалось определить товар. Открой список и попробуй снова.")
        return
    try:
        target_price = _parse_target_price(message.text.strip())
    except ValueError as exc:
        await message.answer(
            f"⚠️ {html.escape(str(exc))}. Попробуй ещё раз или отправь <code>off</code>.",
            parse_mode="HTML",
            reply_markup=ForceReply(
                selective=True,
                input_field_placeholder="Новая цена или off",
            ),
        )
        return

    async with session_factory() as session:
        updated = await update_watch_target(
            session,
            telegram_id=message.from_user.id,
            subscription_id=subscription_id,
            target_price=target_price,
        )
    await state.clear()
    if not updated:
        await message.answer("Товар не найден в твоём списке.")
        return
    async with session_factory() as session:
        watches = await list_watches(session, message.from_user.id)
    watch = next((item for item in watches if item["id"] == subscription_id), None)
    target = (
        _format_price(target_price, watch["currency"])
        if target_price is not None and watch is not None
        else "отключена"
    )
    await message.answer(f"✅ Целевая цена обновлена: {target}.")


@router.message(Command("edit"))
async def command_edit(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    if message.from_user is None or not message.text:
        return
    parts = message.text.split(maxsplit=2)
    if len(parts) != 3 or not parts[1].isdigit():
        await message.answer("Формат: /edit ID ЦЕНА или /edit ID off")
        return
    try:
        target_price = _parse_target_price(parts[2])
    except ValueError as exc:
        await message.answer(str(exc))
        return

    async with session_factory() as session:
        updated = await update_watch_target(
            session,
            telegram_id=message.from_user.id,
            subscription_id=int(parts[1]),
            target_price=target_price,
        )
    if not updated:
        await message.answer("Товар с таким ID не найден в твоём списке.")
        return
    target = f"{target_price:,.2f}".replace(",", " ") if target_price else "отключена"
    await message.answer(
        f"✅ Целевая цена обновлена: {target}"
        + (" (в валюте магазина)." if target_price is not None else ". Уведомления о цели отключены.")
    )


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


def _looks_like_ozon_url(text: str) -> bool:
    candidate = text.strip().strip("<>")
    return re.match(
        r"(?i)^(?:https?://)?(?:[a-z0-9-]+\.)*ozon\.(?:ru|kz|by)(?:/|$)",
        candidate,
    ) is not None


@router.message(lambda message: bool(message.text) and _looks_like_ozon_url(message.text))
async def add_ozon_link_message(
    message: Message,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Allow adding a product by sending its Ozon URL without /add."""
    if message.text:
        await _add_watch_from_url(
            message,
            session_factory,
            raw_url=message.text.strip(),
        )


async def register_bot_commands(bot) -> None:
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Открыть главное меню"),
            BotCommand(command="add", description="Добавить товар"),
            BotCommand(command="list", description="Мои товары и аналитика"),
            BotCommand(command="check", description="Проверить цены сейчас"),
            BotCommand(command="edit", description="Изменить целевую цену"),
            BotCommand(command="del", description="Удалить товар"),
            BotCommand(command="help", description="Помощь"),
            BotCommand(command="cancel", description="Отменить изменение цели"),
        ]
    )
