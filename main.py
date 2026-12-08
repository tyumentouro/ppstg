import asyncio
from typing import Any

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
)

TOKEN = "9237692150:AAEj6eMA5G4ZBx4W3nZVLu0-F8UZaUqZNEk"
# Проверьте расширение файла на сервере: api.php или api.pjp
API_URL = "http://xn----7sbb4bbmfhfl3n.xn--p1ai/api.php"
# Telegram не принимает кириллические домены — используем punycode
ABOUT_URL = "https://xn----7sbb4bbmfhfl3n.xn--p1ai"

dp = Dispatcher()

# Временное хранилище корзин в памяти: {user_id: {product_id: quantity}}
USER_CARTS: dict[int, dict[str, int]] = {}


# --- Работа с API (MySQL на сервере) ---
async def fetch_products() -> list[dict[str, Any]]:
    async with aiohttp.ClientSession() as session:
        async with session.get(
            API_URL, params={"action": "products"}, timeout=10
        ) as resp:
            resp.raise_for_status()
            data = await resp.json(content_type=None)
            return data if isinstance(data, list) else data.get("products", [])


async def create_order_in_db(
    user_id: int, items: list[dict[str, Any]], total: int
) -> dict[str, Any]:
    payload = {"user_id": user_id, "items": items, "total": total}
    async with aiohttp.ClientSession() as session:
        async with session.post(
            API_URL, params={"action": "create_order"}, json=payload, timeout=10
        ) as resp:
            resp.raise_for_status()
            return await resp.json(content_type=None)


async def fetch_user_orders(user_id: int) -> dict[str, list[dict[str, Any]]]:
    async with aiohttp.ClientSession() as session:
        async with session.get(
            API_URL,
            params={"action": "orders", "user_id": str(user_id)},
            timeout=10,
        ) as resp:
            resp.raise_for_status()
            data = await resp.json(content_type=None)
            return {
                "active": data.get("active", []),
                "history": data.get("history", []),
            }


# --- Клавиатуры ---
def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🛍 Каталог"), KeyboardButton(text="🛒 Корзина")],
            [KeyboardButton(text="👤 Личный кабинет"), KeyboardButton(text="ℹ️ О нас")],
        ],
        resize_keyboard=True,
    )


def catalog_kb(products: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{p['title']} — {p['price']} ₽",
                callback_data=f"item:{p['id']}",
            )
        ]
        for p in products
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_card_kb(prod_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Добавить в корзину", callback_data=f"add:{prod_id}"
                )
            ],
            [InlineKeyboardButton(text="⬅️ Назад в каталог", callback_data="catalog")],
        ]
    )


def cart_kb(has_items: bool) -> InlineKeyboardMarkup:
    rows = []
    if has_items:
        rows.append(
            [InlineKeyboardButton(text="✅ Оформить заказ", callback_data="checkout")]
        )
        rows.append(
            [InlineKeyboardButton(text="🗑 Очистить корзину", callback_data="clear_cart")]
        )
    rows.append([InlineKeyboardButton(text="🛍 В каталог", callback_data="catalog")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cabinet_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📦 Актуальные заказы", callback_data="orders:active"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📜 История заказов", callback_data="orders:history"
                )
            ],
        ]
    )


# --- Хэндлеры меню ---
@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        "Добро пожаловать в магазин «Поляна Парк»! Выберите раздел:",
        reply_markup=main_menu_kb(),
    )


@dp.message(F.text == "ℹ️ О нас")
async def about_us(message: Message) -> None:
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🌐 Открыть поляна-парк.рф", url=ABOUT_URL)]
        ]
    )
    await message.answer(
        "Поляна Парк — интерьерный магазин и гравировка.\n"
        "Узнайте больше о нас на официальном сайте:",
        reply_markup=kb,
    )


@dp.message(F.text == "🛍 Каталог")
async def show_catalog_msg(message: Message) -> None:
    try:
        products = await fetch_products()
    except Exception as e:
        await message.answer(f"Ошибка загрузки товаров из базы: {e}")
        return

    if not products:
        await message.answer("Каталог пока пуст.")
        return

    await message.answer("Выберите товар:", reply_markup=catalog_kb(products))


@dp.callback_query(F.data == "catalog")
async def show_catalog_cb(callback: CallbackQuery) -> None:
    try:
        products = await fetch_products()
    except Exception as e:
        await callback.answer(f"Ошибка API: {e}", show_alert=True)
        return

    if callback.message and callback.message.photo:
        await callback.message.delete()
        await callback.message.answer(
            "Выберите товар:", reply_markup=catalog_kb(products)
        )
    else:
        await callback.message.edit_text(
            "Выберите товар:", reply_markup=catalog_kb(products)
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("item:"))
async def show_product(callback: CallbackQuery) -> None:
    prod_id = callback.data.split(":", maxsplit=1)[1]
    try:
        products = await fetch_products()
    except Exception as e:
        await callback.answer(f"Ошибка загрузки: {e}", show_alert=True)
        return

    product = next((p for p in products if str(p["id"]) == prod_id), None)
    if not product:
        await callback.answer("Товар не найден", show_alert=True)
        return

    desc = product.get("description", "Описание отсутствует")
    caption = (
        f"<b>{product['title']}</b>\n\n"
        f"{desc}\n\n"
        f"Цена: <b>{product['price']} ₽</b>"
    )
    image_url = product.get("image_url")

    if image_url:
        if callback.message:
            await callback.message.delete()
        await callback.message.answer_photo(
            photo=image_url,
            caption=caption,
            parse_mode="HTML",
            reply_markup=product_card_kb(prod_id),
        )
    else:
        await callback.message.edit_text(
            caption,
            parse_mode="HTML",
            reply_markup=product_card_kb(prod_id),
        )

    await callback.answer()


# --- Корзина ---
@dp.callback_query(F.data.startswith("add:"))
async def add_to_cart(callback: CallbackQuery) -> None:
    prod_id = callback.data.split(":", maxsplit=1)[1]
    user_cart = USER_CARTS.setdefault(callback.from_user.id, {})
    user_cart[prod_id] = user_cart.get(prod_id, 0) + 1
    await callback.answer("Товар добавлен в корзину!")


async def render_cart(user_id: int) -> tuple[str, bool]:
    user_cart = USER_CARTS.get(user_id, {})
    if not user_cart:
        return "Ваша корзина пуста.", False

    products = await fetch_products()
    products_map = {str(p["id"]): p for p in products}

    lines = ["<b>🛒 Ваша корзина:</b>\n"]
    total = 0
    for prod_id, qty in user_cart.items():
        product = products_map.get(prod_id)
        if not product:
            continue
        subtotal = int(product["price"]) * qty
        total += subtotal
        lines.append(f"• {product['title']} × {qty} шт. = {subtotal} ₽")

    lines.append(f"\n<b>Итого: {total} ₽</b>")
    return "\n".join(lines), True


@dp.message(F.text == "🛒 Корзина")
async def show_cart_msg(message: Message) -> None:
    text, has_items = await render_cart(message.from_user.id)
    await message.answer(text, parse_mode="HTML", reply_markup=cart_kb(has_items))


@dp.callback_query(F.data == "clear_cart")
async def clear_cart(callback: CallbackQuery) -> None:
    USER_CARTS.pop(callback.from_user.id, None)
    await callback.message.edit_text(
        "Корзина очищена.", reply_markup=cart_kb(has_items=False)
    )
    await callback.answer()


@dp.callback_query(F.data == "checkout")
async def checkout_order(callback: CallbackQuery) -> None:
    user_id = callback.from_user.id
    user_cart = USER_CARTS.get(user_id, {})
    if not user_cart:
        await callback.answer("Корзина пуста", show_alert=True)
        return

    try:
        products = await fetch_products()
    except Exception as e:
        await callback.message.edit_text(f"Не удалось загрузить товары: {e}")
        await callback.answer()
        return

    products_map = {str(p["id"]): p for p in products}

    order_items = []
    total = 0
    for prod_id, qty in user_cart.items():
        p = products_map.get(prod_id)
        if p:
            price = int(p["price"])
            total += price * qty
            order_items.append(
                {"id": p["id"], "title": p["title"], "qty": qty, "price": price}
            )

    try:
        res = await create_order_in_db(user_id, order_items, total)
        order_num = res.get("order_id", "новый")
        USER_CARTS.pop(user_id, None)
        await callback.message.edit_text(
            f"✅ Заказ <b>#{order_num}</b> на сумму <b>{total} ₽</b> успешно оформлен!\n"
            "Отслеживать статус можно в личном кабинете.",
            parse_mode="HTML",
        )
    except Exception as e:
        await callback.message.edit_text(f"Не удалось оформить заказ: {e}")

    await callback.answer()


# --- Личный кабинет ---
@dp.message(F.text == "👤 Личный кабинет")
async def personal_cabinet(message: Message) -> None:
    await message.answer(
        f"👤 <b>Личный кабинет</b>\nВаш ID: <code>{message.from_user.id}</code>\n\n"
        "Выберите раздел:",
        parse_mode="HTML",
        reply_markup=cabinet_kb(),
    )


@dp.callback_query(F.data.startswith("orders:"))
async def show_orders(callback: CallbackQuery) -> None:
    section = callback.data.split(":", maxsplit=1)[1]
    try:
        orders_data = await fetch_user_orders(callback.from_user.id)
    except Exception as e:
        await callback.answer(f"Ошибка загрузки заказов: {e}", show_alert=True)
        return

    orders = orders_data.get(section, [])
    title = "📦 Актуальные заказы" if section == "active" else "📜 История заказов"

    if not orders:
        await callback.message.edit_text(
            f"<b>{title}</b>\n\nСписок пока пуст.",
            parse_mode="HTML",
            reply_markup=cabinet_kb(),
        )
        await callback.answer()
        return

    lines = [f"{title}:\n"]
    for o in orders:
        lines.append(
            f"• Заказ #{o['id']} от {o.get('created_at', '—')}\n"
            f"  Сумма: {o['total']} ₽ | Статус: {o.get('status', 'В обработке')}"
        )
    await callback.message.edit_text(
        "\n".join(lines), parse_mode="HTML", reply_markup=cabinet_kb()
    )
    await callback.answer()


async def main() -> None:
    bot = Bot(token=TOKEN)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
    
