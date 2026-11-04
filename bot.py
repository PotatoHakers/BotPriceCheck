import asyncio
import sqlite3
import re
import time
import os
import random
import traceback
from datetime import datetime, timedelta
from dotenv import load_dotenv

import matplotlib
matplotlib.use('Agg') 
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

import undetected_chromedriver as uc
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile, BotCommand
from apscheduler.schedulers.asyncio import AsyncIOScheduler

# --- ЗАГРУЗКА НАСТРОЕК --- #
load_dotenv()
API_TOKEN = os.getenv("BOT_TOKEN")

if not API_TOKEN:
    exit("Ошибка: BOT_TOKEN не найден в файле .env! Проверь название файла и ключа.")

bot = Bot(token=API_TOKEN)
dp = Dispatcher()
scheduler = AsyncIOScheduler()

# Ограничения для стабильности на Windows
browser_semaphore = asyncio.Semaphore(5)
driver_lock = asyncio.Lock()

# --- БАЗА ДАННЫХ --- #
def init_db():
    conn = sqlite3.connect("tracker.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            url TEXT,
            name TEXT,
            target_price REAL,
            last_price REAL,
            notified_price REAL DEFAULT 0
        )
    """)
    # Миграция для старых баз данных
    try:
        cursor.execute("ALTER TABLE items ADD COLUMN notified_price REAL DEFAULT 0")
    except sqlite3.OperationalError:
        pass 

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS price_history (
            item_id INTEGER, price REAL, timestamp TEXT
        )
    """)
    conn.commit()
    conn.close()

def log_price(item_id, price):
    conn = sqlite3.connect("tracker.db")
    conn.execute("INSERT INTO price_history (item_id, price, timestamp) VALUES (?, ?, ?)",
                 (item_id, price, datetime.now().isoformat()))
    conn.commit()
    conn.close()

# --- АНАЛИЗ ЗА СУТКИ --- #
def get_daily_summary(item_id):
    conn = sqlite3.connect("tracker.db")
    cursor = conn.cursor()
    yesterday = (datetime.now() - timedelta(hours=24)).isoformat()
    
    cursor.execute("""
        SELECT price FROM price_history 
        WHERE item_id = ? AND timestamp > ? 
        ORDER BY timestamp
    """, (item_id, yesterday))
    prices = [row[0] for row in cursor.fetchall()]
    conn.close()

    if len(prices) < 2:
        return "📊 Мало данных за сутки."

    min_p = min(prices)
    max_p = max(prices)
    start_p = prices[0]
    end_p = prices[-1]

    if end_p < start_p:
        trend = "📉 Снизилась"
    elif end_p > start_p:
        trend = "📈 Выросла"
    else:
        trend = "➡️ Без изменений"

    return f"{trend} (Мин: `{min_p}`, Макс: `{max_p}`)"

# --- АНАЛИЗ ЗА НЕДЕЛЮ (Безопасный к простоям ПК) --- #
def get_weekly_summary(item_id):
    conn = sqlite3.connect("tracker.db")
    cursor = conn.cursor()
    
    # Берем последние 10 успешных замерений (игнорируем периоды, когда ПК был выключен)
    cursor.execute("""
        SELECT price, timestamp FROM price_history 
        WHERE item_id = ? 
        ORDER BY timestamp DESC 
        LIMIT 10
    """, (item_id,))
    rows = cursor.fetchall()
    conn.close()

    if len(rows) < 2:
        return "📊 Недостаточно замеров."

    rows.reverse()
    prices = [row[0] for row in rows]
    
    start_p = prices[0]
    end_p = prices[-1]
    min_p = min(prices)
    max_p = max(prices)

    diff = end_p - start_p
    diff_percent = (diff / start_p) * 100 if start_p > 0 else 0

    if end_p < start_p:
        trend = f"📉 Тренд вниз ({diff_percent:.1f}%)"
    elif end_p > start_p:
        trend = f"📈 Тренд вверх (+{diff_percent:.1f}%)"
    else:
        trend = "➡️ Стабильно"

    return f"{trend} | Мин: `{min_p}` | Макс: `{max_p}`"

# --- ПАРСЕР --- #
def get_ozon_data(url):
    options = uc.ChromeOptions()
    options.add_argument("--headless")
    driver = None
    try:
        driver = uc.Chrome(options=options)
        driver.get(url)
        time.sleep(10)
        html = driver.page_source
        
        price_match = re.search(r'<meta property="og:price:amount" content="([\d\.,]+)"', html)
        if price_match:
            return float(price_match.group(1).replace(',', '.'))
        
        json_prices = re.findall(r'"price":"?([\d\.,]+)"?', html)
        if json_prices:
            return float(json_prices[0].replace(',', '.'))
        return None
    except Exception as e:
        print(f"Ошибка парсинга: {e}")
        return None
    finally:
        if driver:
            try: driver.quit()
            except: pass

async def bounded_get_ozon_data(url):
    async with browser_semaphore:
        async with driver_lock:
            await asyncio.sleep(1.5)
            return await asyncio.get_event_loop().run_in_executor(None, get_ozon_data, url)

# --- ФОНОВАЯ ПРОВЕРКА (С защитой от спама) --- #
async def background_check_prices(chat_id=None):
    if chat_id:
        print(f"\n🔄 [{datetime.now().strftime('%H:%M:%S')}] Ручная проверка для пользователя {chat_id}...")
    else:
        print(f"\n🔄 [{datetime.now().strftime('%H:%M:%S')}] Старт фоновой проверки цен...")

    conn = sqlite3.connect("tracker.db")
    if chat_id:
        items = conn.execute("SELECT id, user_id, url, target_price, name, notified_price FROM items WHERE user_id = ?", (chat_id,)).fetchall()
    else:
        items = conn.execute("SELECT id, user_id, url, target_price, name, notified_price FROM items").fetchall()
    conn.close()

    if not items: 
        if chat_id:
            await bot.send_message(chat_id, "📭 У вас пока нет добавленных товаров для проверки.")
        return

    async def process_item(iid, uid, url, target, name, notified_price):
        current = await bounded_get_ozon_data(url)
        if current:
            log_price(iid, current)
            conn = sqlite3.connect("tracker.db")
            
            if current <= target:
                if notified_price == 0 or current < notified_price:
                    try: 
                        await bot.send_message(
                            uid, 
                            f"🎯 **ЦЕНА УПАЛА НИЖЕ ЦЕЛИ!**\n📦 [{name}]({url})\n💰 Новая цена: **{current}** (Цель: `{target}`)", 
                            parse_mode="Markdown"
                        )
                        conn.execute("UPDATE items SET last_price = ?, notified_price = ? WHERE id = ?", (current, current, iid))
                    except Exception as e:
                        print(f"⚠️ Ошибка отправки сообщения: {e}")
                else:
                    conn.execute("UPDATE items SET last_price = ? WHERE id = ?", (current, iid))
            else:
                conn.execute("UPDATE items SET last_price = ?, notified_price = 0 WHERE id = ?", (current, iid))
            
            conn.commit()
            conn.close()

    await asyncio.gather(*(process_item(*item) for item in items))
    
    if chat_id:
        await bot.send_message(chat_id, "✅ **Проверка завершена! Актуальные данные:**", parse_mode="Markdown")
        await send_list(chat_id)
    
    print(f"🏁 [{datetime.now().strftime('%H:%M:%S')}] Проверка завершена!")

# --- ВЕЧЕРНЯЯ РАССЫЛКА СВОДКИ (В 19:00) --- #
async def daily_summary_task():
    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Отправка вечерней сводки...")
    conn = sqlite3.connect("tracker.db")
    users = conn.execute("SELECT DISTINCT user_id FROM items").fetchall()
    conn.close()

    for user in users:
        uid = user[0]
        try:
            await bot.send_message(uid, "📊 **Вечерняя сводка цен за день:**", parse_mode="Markdown")
            await send_list(uid)
        except Exception as e:
            print(f"Не удалось отправить сводку пользователю {uid}: {e}")

# --- ФУНКЦИЯ ВЫВОДА СПИСКА И АНАЛИЗА --- #
async def send_list(user_id):
    conn = sqlite3.connect("tracker.db")
    rows = conn.execute("SELECT id, name, target_price, last_price, url FROM items WHERE user_id = ?", (user_id,)).fetchall()
    conn.close()
    
    if not rows:
        await bot.send_message(user_id, "📭 Список подписок пуст.")
        return
        
    text = "📋 **Ваши товары и аналитика:**\n\n"
    for r in rows:
        iid, name, target, last_price, url = r
        daily_summary = get_daily_summary(iid)
        weekly_summary = get_weekly_summary(iid)
        
        text += f"🔹 `{iid}`. [{name}]({url})\n"
        text += f"🎯 Цель: `{target}` | 🕒 Сейчас: `{last_price}`\n"
        text += f"⏱ За сутки: {daily_summary}\n"
        text += f"📅 За неделю: {weekly_summary}\n\n"
        
    await bot.send_message(user_id, text, parse_mode="Markdown", disable_web_page_preview=True)

# --- КОМАНДЫ БОТА --- #
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer("🤖 **Бот Ozon запущен!**\n\n"
                         "➕ /add [URL] [Цена] [Имя] — добавить товар\n"
                         "📋 /list — показать список и аналитику\n"
                         "🔄 /check — проверить цены вручную\n"
                         "🗑 /del [ID] — удалить товар", parse_mode="Markdown")

@dp.message(Command("add"))
async def cmd_add(message: types.Message):
    try:
        parts = message.text.split(maxsplit=3)
        if len(parts) < 4:
            return await message.answer("⚠️ Формат: `/add [URL] [Цена] [Имя]`")
        
        url, target, name = parts[1], float(parts[2].replace(',', '.')), parts[3]
        msg = await message.answer(f"⏳ Проверяю товар '{name}'...")
        
        current = await bounded_get_ozon_data(url)
        if current:
            conn = sqlite3.connect("tracker.db")
            cursor = conn.cursor()
            init_notified = current if current <= target else 0
            cursor.execute("""
                INSERT INTO items (user_id, url, name, target_price, last_price, notified_price) 
                VALUES (?, ?, ?, ?, ?, ?)
            """, (message.from_user.id, url, name, target, current, init_notified))
            new_id = cursor.lastrowid
            conn.commit()
            conn.close()
            log_price(new_id, current)
            await msg.edit_text(f"✅ Товар успешно добавлен! ID товара: `{new_id}`\nТекущая цена: `{current}`", parse_mode="Markdown")
        else:
            await msg.edit_text("❌ Не удалось получить цену. Проверьте правильность ссылки.")
    except Exception as e:
        await message.answer(f"⚠️ Ошибка при добавлении: {e}")

@dp.message(Command("list"))
async def cmd_list(message: types.Message):
    await send_list(message.from_user.id)

@dp.message(Command("del"))
async def cmd_del(message: types.Message):
    try:
        iid = message.text.split()[1]
        conn = sqlite3.connect("tracker.db")
        cursor = conn.cursor()
        cursor.execute("DELETE FROM items WHERE id = ? AND user_id = ?", (iid, message.from_user.id))
        if cursor.rowcount > 0:
            await message.answer(f"🗑 Товар `{iid}` удален.")
        else:
            await message.answer("❓ Товар с таким ID не найден в вашем списке.")
        conn.commit()
        conn.close()
    except:
        await message.answer("⚠️ Неверный формат. Используйте: `/del [ID]`")

@dp.message(Command("edit"))
async def cmd_edit(message: types.Message):
    try:
        parts = message.text.split(maxsplit=3)
        if len(parts) < 4:
            return await message.answer(
                "⚠️ **Неверный формат!**\n"
                "Используйте: `/edit [ID] [Новая_цель] [Новое_имя]`\n"
                "Пример: `/edit 1 15000 Новый телевизор LG`", 
                parse_mode="Markdown"
            )
        
        iid = parts[1]
        try:
            new_target = float(parts[2].replace(',', '.'))
        except ValueError:
            return await message.answer("⚠️ Ошибка: цена должна быть числом!")
            
        new_name = parts[3]
        
        conn = sqlite3.connect("tracker.db")
        cursor = conn.cursor()
        
        # Проверяем, существует ли товар и принадлежит ли он текущему пользователю
        cursor.execute("SELECT id FROM items WHERE id = ? AND user_id = ?", (iid, message.from_user.id))
        item = cursor.fetchone()
        
        if not item:
            conn.close()
            return await message.answer("❓ Товар с таким ID не найден в вашем списке.")
            
        # Обновляем целевую цену и имя в базе данных
        cursor.execute("""
            UPDATE items 
            SET target_price = ?, name = ? 
            WHERE id = ? AND user_id = ?
        """, (new_target, new_name, iid, message.from_user.id))
        
        conn.commit()
        conn.close()
        
        await message.answer(
            f"✅ **Товар `{iid}` успешно обновлен!**\n"
            f"📦 Имя: `{new_name}`\n"
            f"🎯 Новая цель: `{new_target}`", 
            parse_mode="Markdown"
        )
    except Exception as e:
        await message.answer(f"⚠️ Ошибка при редактировании: {e}")

@dp.message(Command("check"))
async def cmd_check(message: types.Message):
    status_msg = await message.answer("🔄 **Идет проверка цен...** Пожалуйста, подождите.", parse_mode="Markdown")
    
    await background_check_prices(message.from_user.id)
    
    try:
        await bot.delete_message(chat_id=message.chat.id, message_id=status_msg.message_id)
    except Exception:
        pass
        

# --- ЗАПУСК --- #
async def main():
    init_db()
    
    print("🚀 Бот запущен, выполняем первичную проверку цен...")
    asyncio.create_task(background_check_prices())

    await bot.set_my_commands([
        BotCommand(command="start", description="Инфо"),
        BotCommand(command="add", description="Добавить товар"),
        BotCommand(command="list", description="Мой список"),
        BotCommand(command="check", description="Проверить цены"),
        BotCommand(command="edit", description="Изменить товар"),
        BotCommand(command="del", description="Удалить по ID")
        
    ])
    
    # 1. Фоновая проверка каждый час
    scheduler.add_job(background_check_prices, "interval", hours=1)
    
    # 2. Вечерняя сводка каждый день в 19:00
    scheduler.add_job(daily_summary_task, "cron", hour=19, minute=0)
    
    scheduler.start()
    await dp.start_polling(bot)

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except:
        print(traceback.format_exc())