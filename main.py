import asyncio
import time
import hashlib
import re

from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton,
    LabeledPrice, PreCheckoutQuery
)
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest

from config import *

bot = Bot(TOKEN, parse_mode=ParseMode.HTML)
dp = Dispatcher()

# ---------------- ХРАНИЛИЩА ----------------
user_last_message = {}     # user_id -> (hash, time)
global_messages = {}       # hash -> user_id
paid_posts = {}            # message_id -> data

LINK_RE = re.compile(r"(https?://|t\.me/|@\w+)", re.I)


# ---------------- УТИЛИТЫ ----------------
def normalize(text: str) -> str:
    text = text.lower()
    text = text.replace("@", "а").replace("0", "о").replace("*", "")
    return text


def has_bad_words(text: str) -> bool:
    words = set(normalize(text).split())
    return not BAD_WORDS.isdisjoint(words)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def is_ad(text: str) -> bool:
    t = text.lower()
    if LINK_RE.search(t):
        return True
    return any(word in t for word in AD_WORDS)


# ---------------- МОДЕРАЦИЯ ----------------
@dp.message(F.text)
async def moderation(message: Message):
    uid = message.from_user.id
    text = message.text.strip()
    now = time.time()

    # МАТ
    if has_bad_words(text):
        await message.delete()
        return

    h = text_hash(text)

    # ПОВТОР ОТ ТОГО ЖЕ
    if uid in user_last_message:
        last_hash, last_time = user_last_message[uid]
        if h == last_hash and now - last_time < REPEAT_TIMEOUT:
            await message.delete()
            return

    user_last_message[uid] = (h, now)

    # ОДИНАКОВОЕ ОТ РАЗНЫХ
    if h in global_messages and global_messages[h] != uid:
        await message.delete()
        return

    global_messages[h] = uid

    # РЕКЛАМА
    if is_ad(text):
        await message.delete()
        return

    # КНОПКА ПРОДВИЖЕНИЯ
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Продвинуть объявление", callback_data=f"promo:{message.message_id}")]
    ])
    await message.reply("Хотите продвинуть объявление?", reply_markup=kb)


# ---------------- ПРОДВИЖЕНИЕ ----------------
@dp.callback_query(F.data.startswith("promo:"))
async def promo_menu(call):
    msg_id = int(call.data.split(":")[1])

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="TOP 1 — 50⭐", callback_data=f"pay:TOP1:{msg_id}")],
        [InlineKeyboardButton(text="TOP 2 — 100⭐", callback_data=f"pay:TOP2:{msg_id}")],
        [InlineKeyboardButton(text="TOP 3 — 200⭐", callback_data=f"pay:TOP3:{msg_id}")]
    ])
    await call.message.edit_text("Выберите тариф:", reply_markup=kb)


@dp.callback_query(F.data.startswith("pay:"))
async def pay(call):
    _, tariff, msg_id = call.data.split(":")
    price = TARIFFS[tariff]["price"]

    prices = [LabeledPrice(label=tariff, amount=price)]
    await bot.send_invoice(
        chat_id=call.from_user.id,
        title="Продвижение объявления",
        description=f"Тариф {tariff}",
        payload=f"{tariff}:{msg_id}",
        provider_token="",  # ⭐ Stars → пусто
        currency="XTR",
        prices=prices
    )


@dp.pre_checkout_query()
async def pre_checkout(pre: PreCheckoutQuery):
    await bot.answer_pre_checkout_query(pre.id, ok=True)


@dp.message(F.successful_payment)
async def success(message: Message):
    payload = message.successful_payment.invoice_payload
    tariff, msg_id = payload.split(":")
    msg_id = int(msg_id)

    interval = TARIFFS[tariff]["interval"]
    end_time = time.time() + 24 * 60 * 60

    paid_posts[msg_id] = {
        "chat": message.chat.id,
        "interval": interval,
        "end": end_time
    }

    try:
        await bot.pin_chat_message(message.chat.id, msg_id)
    except TelegramBadRequest:
        pass


# ---------------- АВТОПОВТОР ----------------
async def repeater():
    while True:
        now = time.time()
        for msg_id, data in list(paid_posts.items()):
            if now > data["end"]:
                try:
                    await bot.unpin_chat_message(data["chat"], msg_id)
                except:
                    pass
                del paid_posts[msg_id]
                continue

            try:
                await bot.forward_message(
                    chat_id=data["chat"],
                    from_chat_id=data["chat"],
                    message_id=msg_id
                )
            except:
                pass

        await asyncio.sleep(60)


async def main():
    asyncio.create_task(repeater())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
