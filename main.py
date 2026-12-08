import os
import re
import asyncio
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    PreCheckoutQuery,
    LabeledPrice,
)
from dotenv import load_dotenv

load_dotenv()
bot_token = os.getenv('BOT_TOKEN') 

TOKEN = Bot(bot_token)
PROVIDER_TOKEN = "ТОКЕН_ПРОВЙДЕРА_ОПЛАТЫ"

PRODUCTS = {
    "1": {"title": "Гайд по Python", "price_rub": 500},
    "2": {"title": "Чек-лист запуска", "price_rub": 300},
}

dp = Dispatcher()


def catalog_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{item['title']} — {item['price_rub']} ₽",
                callback_data=f"buy:{prod_id}",
            )
        ]
        for prod_id, item in PRODUCTS.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        "Добро пожаловать в магазин! Выберите товар:",
        reply_markup=catalog_keyboard(),
    )


@dp.callback_query(F.data.startswith("buy:"))
async def process_buy(callback: CallbackQuery, bot: Bot) -> None:
    prod_id = callback.data.split(":", maxsplit=1)[1]
    product = PRODUCTS.get(prod_id)
    if not product:
        await callback.answer("Товар не найден", show_alert=True)
        return

    prices = [LabeledPrice(label=product["title"], amount=product["price_rub"] * 100)]
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=product["title"],
        description=f"Покупка: {product['title']}",
        payload=f"order_{prod_id}",
        provider_token=PROVIDER_TOKEN,
        currency="RUB",
        prices=prices,
    )
    await callback.answer()


@dp.pre_checkout_query()
async def on_pre_checkout(pre_checkout_query: PreCheckoutQuery) -> None:
    await pre_checkout_query.answer(ok=True)


@dp.message(F.successful_payment)
async def on_successful_payment(message: Message) -> None:
    await message.answer("Оплата прошла успешно! Спасибо за заказ.")


async def main() -> None:
    bot = Bot(token=TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
