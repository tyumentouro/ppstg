import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

from api import call

BOT_TOKEN = os.getenv("BOT_TOKEN", "")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("bot")

dp = Dispatcher()

# ======== Главное меню (reply-клавиатура) ========

MAIN_MENU = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📦 Каталог"), KeyboardButton(text="🛒 Корзина")],
        [KeyboardButton(text="📋 Заказы"), KeyboardButton(text="👤 Профиль")],
    ],
    resize_keyboard=True,
)

# ======== Inline-клавиатуры ========

def products_keyboard(products: list) -> InlineKeyboardMarkup:
    """Кнопки каталога: 'Название — цена'."""
    rows = []
    for p in products:
        title = p.get("name", "Товар")
        price = p.get("price", "")
        rows.append([InlineKeyboardButton(
            text=f"{title} — {price} ₽",
            callback_data=f"buy:{p['id']}",
        )])
    rows.append([InlineKeyboardButton(text="◀️ В меню", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def order_confirmed_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛍 Ещё что-нибудь", callback_data="catalog")],
        [InlineKeyboardButton(text="◀️ В меню", callback_data="menu")],
    ])


# ======== Хендлеры: команды ========

@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer(
        "🌿 ПолянаПарк — магазин.\n\nВыберите раздел:",
        reply_markup=MAIN_MENU,
    )
    try:
        await call("upsert_user", {
            "telegram_id": message.from_user.id,
            "username": message.from_user.username or "",
            "first_name": message.from_user.first_name or "",
        })
    except RuntimeError as e:
        logger.error("Ошибка сохранения пользователя: %s", e)


@dp.message(Command("menu"))
async def cmd_menu(message: Message) -> None:
    await message.answer("Главное меню:", reply_markup=MAIN_MENU)


@dp.message(Command("orders"))
async def cmd_orders(message: Message) -> None:
    await show_orders(message)


# ======== Хендлеры: кнопки главного меню ========

@dp.message(F.text == "📦 Каталог")
async def btn_catalog(message: Message) -> None:
    try:
        products = await call("get_products")
    except RuntimeError as e:
        logger.error("Ошибка получения каталога: %s", e)
        await message.answer("Не удалось загрузить каталог, попробуйте позже",
                             reply_markup=MAIN_MENU)
        return

    if not products:
        await message.answer("Каталог пока пуст 😔", reply_markup=MAIN_MENU)
        return

    await message.answer("Выберите товар:", reply_markup=products_keyboard(products))


@dp.message(F.text == "🛒 Корзина")
async def btn_cart(message: Message) -> None:
    await message.answer(
        "🛒 Корзина пока не реализована.\n"
        "Заказ можно оформить через каталог — каждый выбранный товар сразу создаёт заказ.",
        reply_markup=MAIN_MENU,
    )


@dp.message(F.text == "📋 Заказы")
async def btn_orders(message: Message) -> None:
    await show_orders(message)


@dp.message(F.text == "👤 Профиль")
async def btn_profile(message: Message) -> None:
    try:
        user = await call("get_user", {"telegram_id": message.from_user.id})
    except RuntimeError as e:
        logger.error("Ошибка получения профиля: %s", e)
        await message.answer("Не удалось загрузить профиль, попробуйте позже",
                             reply_markup=MAIN_MENU)
        return

    if not user:
        await message.answer("Профиль не найден. Нажмите /start, чтобы обновить данные.",
                             reply_markup=MAIN_MENU)
        return

    lines = [
        "👤 Ваш профиль:",
        f"Имя: {user.get('name') or '—'}",
        f"Username: @{user.get('username')}" if user.get("username") else "Username: —",
        f"Баланс: {user.get('balance', '0.00')} ₽",
    ]
    await message.answer("\n".join(lines), reply_markup=MAIN_MENU)


# ======== Хендлеры: inline-кнопки ========

@dp.callback_query(F.data == "menu")
async def cb_menu(callback: CallbackQuery) -> None:
    await callback.message.edit_text("Главное меню:", reply_markup=MAIN_MENU)
    await callback.answer()


@dp.callback_query(F.data == "catalog")
async def cb_catalog(callback: CallbackQuery) -> None:
    try:
        products = await call("get_products")
    except RuntimeError as e:
        logger.error("Ошибка получения каталога: %s", e)
        await callback.answer("Не удалось загрузить каталог, попробуйте позже",
                              show_alert=True)
        return

    if not products:
        await callback.message.edit_text("Каталог пока пуст 😔")
        await callback.answer()
        return

    await callback.message.edit_text("Выберите товар:",
                                     reply_markup=products_keyboard(products))
    await callback.answer()


@dp.callback_query(F.data.startswith("buy:"))
async def cb_buy(callback: CallbackQuery) -> None:
    try:
        product_id = int(callback.data.split(":", 1)[1])
        result = await call("create_order", {
            "telegram_id": callback.from_user.id,
            "product_id": product_id,
            "quantity": 1,
        })
    except (ValueError, RuntimeError) as e:
        logger.error("Ошибка создания заказа: %s", e)
        await callback.answer("Не удалось оформить заказ, попробуйте позже", show_alert=True)
        return

    order_id = (result or {}).get("order_id", "—")
    await callback.message.edit_text(
        f"✅ Заказ №{order_id} принят!\n"
        "Мы свяжемся с вами для уточнения деталей.",
        reply_markup=order_confirmed_keyboard(),
    )
    await callback.answer()


@dp.callback_query(F.data == "my_orders")
async def cb_my_orders(callback: CallbackQuery) -> None:
    try:
        orders = await call("get_orders", {"telegram_id": callback.from_user.id})
    except RuntimeError as e:
        logger.error("Ошибка получения заказов: %s", e)
        await callback.answer("Не удалось загрузить заказы", show_alert=True)
        return

    if not orders:
        await callback.message.edit_text("У вас пока нет заказов.")
        await callback.answer()
        return

    lines = ["📦 Ваши заказs:", ""]
    for o in orders:
        lines.append(
            f"• №{o.get('id', '—')} — товар {o.get('product_id', '—')}, "
            f"кол-во {o.get('quantity', 1)}, статус: {o.get('status', 'new')}"
        )
    lines.append("")
    await callback.message.edit_text("\n".join(lines))
    await callback.answer()


# ======== Вспомогательное ========

async def show_orders(message: Message) -> None:
    """Выводим список заказов пользователя."""
    try:
        orders = await call("get_orders", {"telegram_id": message.from_user.id})
    except RuntimeError as e:
        logger.error("Ошибка получения заказов: %s", e)
        await message.answer("Не удалось загрузить заказы, попробуйте позже",
                             reply_markup=MAIN_MENU)
        return

    if not orders:
        await message.answer("У вас пока нет заказов. Загляните в каталог! 🛍",
                             reply_markup=MAIN_MENU)
        return

    lines = ["📦 Ваши заказы:", ""]
    for o in orders:
        lines.append(
            f"• №{o.get('id', '—')} — товар {o.get('product_id', '—')}, "
            f"кол-во {o.get('quantity', 1)}, статус: {o.get('status', 'new')}"
        )
    lines.append("")
    lines.append("Главное меню:")
    await message.answer("\n".join(lines), reply_markup=MAIN_MENU)


# ======== Точка входа ========

async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Не задана переменная BOT_TOKEN")
    bot = Bot(token=BOT_TOKEN)
    logger.info("Бот запускается…")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
