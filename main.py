import asyncio
import logging
import math
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    LabeledPrice,
    Message,
    ReplyKeyboardMarkup,
)

from api import call

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

RUB_PER_STAR = 5.0  # курс: 1 звезда ≈ 5 ₽; поправьте под себя

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("bot")

dp = Dispatcher()


def rub_to_stars(rub: float) -> int:
    return max(1, math.ceil(rub / RUB_PER_STAR))


# ======== Клавиатуры ========

MAIN_MENU = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📦 Каталог"), KeyboardButton(text="🛒 Корзина")],
        [KeyboardButton(text="📋 Заказы"), KeyboardButton(text="👤 Профиль")],
    ],
    resize_keyboard=True,
)


def products_keyboard(products: list) -> InlineKeyboardMarkup:
    rows = []
    for p in products:
        title = p.get("name", "Товар")
        price = p.get("price", "")
        rows.append([InlineKeyboardButton(
            text=f"{title} — {price} ₽",
            callback_data=f"buy:{p['id']}",
        )])
    rows.append([InlineKeyboardButton(text="🛒 Корзина", callback_data="cart")])
    rows.append([InlineKeyboardButton(text="◀️ В меню", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cart_keyboard(items: list) -> InlineKeyboardMarkup:
    rows = []
    for it in items:
        rows.append([InlineKeyboardButton(
            text=f"❌ {it.get('name', 'Товар')} ×{it.get('quantity', 1)}",
            callback_data=f"cart_del:{it['id']}",
        )])
    if items:
        rows.append([InlineKeyboardButton(text="✅ Оформить заказ", callback_data="checkout")])
        rows.append([InlineKeyboardButton(text="🗑 Очистить корзину", callback_data="cart_clear")])
    rows.append([InlineKeyboardButton(text="◀️ В меню", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pay_keyboard(total: float) -> InlineKeyboardMarkup:
    stars = rub_to_stars(total)
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"⭐ Оплатить звёздами ({stars} ⭐)",
                              callback_data=f"pay_stars:{total}")],
        [InlineKeyboardButton(text="💳 Оплатить по СБП", callback_data="pay_sbp")],
        [InlineKeyboardButton(text="◀️ В меню", callback_data="menu")],
    ])


def topup_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for rub in (100, 300, 500, 1000):
        rows.append([InlineKeyboardButton(
            text=f"⭐ {rub} ₽ ({rub_to_stars(rub)} звёзд)",
            callback_data=f"topup:{rub}",
        )])
    rows.append([InlineKeyboardButton(text="◀️ В меню", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 Все заказы", callback_data="admin_orders")],
        [InlineKeyboardButton(text="📦 Товары", callback_data="admin_products")],
    ])


def added_to_cart_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛒 Перейти в корзину", callback_data="cart")],
        [InlineKeyboardButton(text="🛍 Продолжить покупки", callback_data="catalog")],
    ])


def order_confirmed_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛍 Ещё что-нибудь", callback_data="catalog")],
        [InlineKeyboardButton(text="◀️ В меню", callback_data="menu")],
    ])


# ======== Команды ========

@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer("🌿 ПолянаПарк — магазин.\n\nВыберите раздел:", reply_markup=MAIN_MENU)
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


@dp.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    if message.from_user.id != ADMIN_ID:
        await message.answer("Команда доступна только администратору.")
        return
    await message.answer("🛠 Админ-панель:", reply_markup=admin_keyboard())


# ======== Кнопки главного меню ========

@dp.message(F.text == "📦 Каталог")
async def btn_catalog(message: Message) -> None:
    await send_catalog(message)


@dp.message(F.text == "🛒 Корзина")
async def btn_cart(message: Message) -> None:
    await show_cart(message)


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

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⭐ Пополнить баланс", callback_data="topup_menu")],
        [InlineKeyboardButton(text="◀️ В меню", callback_data="menu")],
    ])
    await message.answer(
        "👤 Ваш профиль:\n"
        f"Имя: {user.get('name') or '—'}\n"
        f"Username: @{user.get('username')}" if user.get("username") else "Username: —",
        f"Баланс: {user.get('balance', '0.00')} ₽",
        reply_markup=kb,
    )


# ======== Каталог и покупка ========

async def send_catalog(target: Message) -> None:
    try:
        products = await call("get_products")
    except RuntimeError as e:
        logger.error("Ошибка получения каталога: %s", e)
        await target.answer("Не удалось загрузить каталог, попробуйте позже",
                            reply_markup=MAIN_MENU)
        return

    if not products:
        await target.answer("Каталог пока пуст 😔", reply_markup=MAIN_MENU)
        return

    await target.answer("Выберите товар:", reply_markup=products_keyboard(products))


@dp.callback_query(F.data == "catalog")
async def cb_catalog(callback: CallbackQuery) -> None:
    await callback.answer()
    await send_catalog(callback.message)


@dp.callback_query(F.data.startswith("buy:"))
async def cb_buy(callback: CallbackQuery) -> None:
    try:
        product_id = int(callback.data.split(":", 1)[1])
        await call("cart_add", {
            "telegram_id": callback.from_user.id,
            "product_id": product_id,
            "quantity": 1,
        })
    except (ValueError, RuntimeError) as e:
        logger.error("Ошибка добавления в корзину: %s", e)
        await callback.answer("Не удалось добавить товар, попробуйте позже", show_alert=True)
        return

    await callback.message.answer("✅ Товар добавлен в корзину.",
                                  reply_markup=added_to_cart_keyboard())
    await callback.answer()


# ======== Корзина ========

async def show_cart(target: Message) -> None:
    try:
        items = await call("cart_get", {"telegram_id": target.from_user.id})
    except RuntimeError as e:
        logger.error("Ошибка получения корзины: %s", e)
        await target.answer("Не удалось загрузить корзину, попробуйте позже",
                            reply_markup=MAIN_MENU)
        return

    if not items:
        await target.answer("🛒 Корзина пуста. Загляните в каталог!",
                            reply_markup=MAIN_MENU)
        return

    lines = ["🛒 Ваша корзина:", ""]
    total = 0.0
    for it in items:
        total += float(it.get("sum", 0))
        lines.append(f"• {it.get('name', 'Товар')} ×{it.get('quantity', 1)} — {it.get('sum', 0)} ₽")
    lines.append("")
    lines.append(f"Итого: {total} ₽")
    await target.answer("\n".join(lines), reply_markup=cart_keyboard(items))


@dp.callback_query(F.data == "cart")
async def cb_cart(callback: CallbackQuery) -> None:
    await callback.answer()
    await show_cart(callback.message)


@dp.callback_query(F.data == "cart_clear")
async def cb_cart_clear(callback: CallbackQuery) -> None:
    try:
        await call("cart_clear", {"telegram_id": callback.from_user.id})
    except RuntimeError as e:
        logger.error("Ошибка очистки корзины: %s", e)
        await callback.answer("Не удалось очистить корзину", show_alert=True)
        return
    await callback.message.answer("🗑 Корзина очищена.", reply_markup=MAIN_MENU)
    await callback.answer()


@dp.callback_query(F.data.startswith("cart_del:"))
async def cb_cart_del(callback: CallbackQuery) -> None:
    try:
        cart_id = int(callback.data.split(":", 1)[1])
        await call("cart_remove", {
            "telegram_id": callback.from_user.id,
            "cart_id": cart_id,
        })
    except (ValueError, RuntimeError) as e:
        logger.error("Ошибка удаления из корзины: %s", e)
        await callback.answer("Не удалось удалить товар", show_alert=True)
        return
    await callback.answer("Удалено")
    await show_cart(callback.message)


@dp.callback_query(F.data == "checkout")
async def cb_checkout(callback: CallbackQuery) -> None:
    try:
        result = await call("checkout_cart", {"telegram_id": callback.from_user.id})
    except RuntimeError as e:
        logger.error("Ошибка оформления заказа: %s", e)
        await callback.answer("Не удалось оформить заказ, попробуйте позже", show_alert=True)
        return

    data = result or {}
    order_ids = data.get("order_ids") or []
    total = float(data.get("total", 0))

    if not order_ids:
        await callback.answer("Корзина пуста", show_alert=True)
        return

    ids_str = ", ".join(str(i) for i in order_ids)
    await callback.message.answer(
        f"✅ Заказ(ы) №{ids_str} оформлен!\nСумма: {total} ₽\n\nВыберите способ оплаты:",
        reply_markup=pay_keyboard(total),
    )
    await callback.answer()


# ======== Оплата ========

@dp.callback_query(F.data.startswith("pay_stars:"))
async def cb_pay_stars(callback: CallbackQuery) -> None:
    try:
        total = float(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.answer("Ошибка данных", show_alert=True)
        return

    stars = rub_to_stars(total)
    try:
        await callback.message.bot.send_invoice(
            chat_id=callback.from_user.id,
            title="Оплата заказа",
            description=f"Оплата заказов на сумму {total} ₽",
            payload=f"order:{total}",
            currency="XTR",
            prices=[LabeledPrice(label="Оплата", amount=stars)],
        )
    except Exception as e:
        logger.error("Ошибка выставления счёта: %s", e)
        await callback.answer("Не удалось выставить счёт, попробуйте позже", show_alert=True)
        return
    await callback.answer()


@dp.callback_query(F.data == "pay_sbp")
async def cb_pay_sbp(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.answer(
        "💳 Оплата по СБП будет подключена позже.\n"
        "Заказ сохранён со статусом «new» — после подключения кнопка оплатит его напрямую."
    )


@dp.message(F.successful_payment)
async def on_successful_payment(message: Message) -> None:
    sp = message.successful_payment
    stars = sp.total_amount
    rub = stars * RUB_PER_STAR
    try:
        await call("add_balance", {"telegram_id": message.from_user.id, "amount": rub})
        if sp.invoice_payload.startswith("order"):
            await call("mark_orders_paid", {"telegram_id": message.from_user.id})
            await message.answer(
                f"✅ Оплата {stars} ⭐ принята ({rub:.2f} ₽).\n"
                "Баланс пополнен, заказы отмечены как оплаченные."
            )
        else:
            user = await call("get_user", {"telegram_id": message.from_user.id})
            balance = (user or {}).get("balance", "?")
            await message.answer(
                f"✅ Баланс пополнен на {rub:.2f} ₽ ({stars} ⭐).\n"
                f"Текущий баланс: {balance} ₽"
            )
    except RuntimeError as e:
        logger.error("Ошибка зачисления платежа: %s", e)
        await message.answer("Платёж получен, но зачисление не прошло — напишите администратору.")


@dp.callback_query(F.data == "topup_menu")
async def cb_topup_menu(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.answer("Выберите сумму пополнения:", reply_markup=topup_keyboard())


@dp.callback_query(F.data.startswith("topup:"))
async def cb_topup(callback: CallbackQuery) -> None:
    try:
        rub = float(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.answer("Ошибка данных", show_alert=True)
        return

    stars = rub_to_stars(rub)
    try:
        await callback.message.bot.send_invoice(
            chat_id=callback.from_user.id,
            title="Пополнение баланса",
            description=f"Пополнение баланса на {rub:.0f} ₽",
            payload=f"topup:{rub}",
            currency="XTR",
            prices=[LabeledPrice(label="Пополнение", amount=stars)],
        )
    except Exception as e:
        logger.error("Ошибка выставления счёта: %s", e)
        await callback.answer("Не удалось выставить счёт, попробуйте позже", show_alert=True)
        return
    await callback.answer()


# ======== Заказы ========

@dp.callback_query(F.data == "my_orders")
async def cb_my_orders(callback: CallbackQuery) -> None:
    await callback.answer()
    await show_orders(callback.message)


async def show_orders(target: Message) -> None:
    try:
        orders = await call("get_orders", {"telegram_id": target.from_user.id})
    except RuntimeError as e:
        logger.error("Ошибка получения заказов: %s", e)
        await target.answer("Не удалось загрузить заказы, попробуйте позже",
                            reply_markup=MAIN_MENU)
        return

    if not orders:
        await target.answer("У вас пока нет заказов. Загляните в каталог! 🛍",
                            reply_markup=MAIN_MENU)
        return

    lines = ["📦 Ваши заказы:", ""]
    for o in orders:
        lines.append(
            f"• №{o.get('id', '—')} — {o.get('product_name') or 'товар ' + str(o.get('product_id', '—'))}, "
            f"кол-во {o.get('quantity', 1)}, статус: {o.get('status', 'new')}"
        )
    lines.append("")
    lines.append("Главное меню:")
    await target.answer("\n".join(lines), reply_markup=MAIN_MENU)


# ======== Меню (inline) ========

@dp.callback_query(F.data == "menu")
async def cb_menu(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.answer("Главное меню:", reply_markup=MAIN_MENU)


# ======== Админ-панель ========

@dp.callback_query(F.data == "admin_orders")
async def cb_admin_orders(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа", show_alert=True)
        return
    try:
        orders = await call("get_all_orders")
    except RuntimeError as e:
        logger.error("Ошибка получения заказов (админ): %s", e)
        await callback.answer("Не удалось загрузить заказы", show_alert=True)
        return

    await callback.answer()
    if not orders:
        await callback.message.answer("Заказов пока нет.")
        return

    lines = ["📋 Последние заказы:", ""]
    for o in orders:
        lines.append(
            f"• №{o.get('id', '—')} | tg:{o.get('telegram_id', '—')} | "
            f"{o.get('product_name') or 'товар ' + str(o.get('product_id', '—'))} ×{o.get('quantity', 1)} "
            f"| {o.get('status', 'new')}"
        )
    await callback.message.answer("\n".join(lines), reply_markup=admin_keyboard())


@dp.callback_query(F.data == "admin_products")
async def cb_admin_products(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа", show_alert=True)
        return
    try:
        products = await call("admin_products")
    except RuntimeError as e:
        logger.error("Ошибка получения товаров (админ): %s", e)
        await callback.answer("Не удалось загрузить товары", show_alert=True)
        return

    await callback.answer()
    if not products:
        await callback.message.answer("Товаров нет.")
        return

    lines = ["📦 Товары:", ""]
    for p in products:
        active = "✅" if int(p.get("is_active", 0)) else "🚫"
        lines.append(f"• №{p.get('id', '—')} {active} {p.get('name', '—')} — {p.get('price', 0)} ₽")
    await callback.message.answer("\n".join(lines), reply_markup=admin_keyboard())


# ======== Точка входа ========

async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Не задана переменная BOT_TOKEN")
    bot = Bot(token=BOT_TOKEN)
    logger.info("Бот запускается…")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
