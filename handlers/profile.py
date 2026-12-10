from datetime import datetime

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from db import db
from keyboards import OrderCB, history_kb, back_kb

router = Router()

STATUS_RU = {
    "new": "🆕 ожидает оплаты",
    "paid": "💰 оплачен",
    "delivered": "📦 доставлен",
    "cancelled": "❌ отменён",
}


def profile_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Пополнить баланс", callback_data="topup_start")],
        [InlineKeyboardButton(text="🟢 Текущие заказы", callback_data=OrderCB(action="current").pack())],
        [InlineKeyboardButton(text="📜 История заказов", callback_data=OrderCB(action="history").pack())],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")],
    ])


@router.message(F.text == "👤 Профиль")
async def profile(message: Message):
    user = await db.get_or_create_user(
        message.from_user.id, message.from_user.full_name,
        message.from_user.username or "",
    )
    await message.answer(
        "👤 <b>Личный кабинет</b>\n\n"
        f"Имя: {message.from_user.full_name}\n"
        f"ID: <code>{message.from_user.id}</code>\n"
        f"💰 Баланс: <b>{float(user['balance']):.2f} ₽</b>\n\n"
        "Ниже — текущие и прошлые заказы, пополнение баланса.",
        reply_markup=profile_kb(),
    )


async def _orders_list(q: CallbackQuery, current: bool):
    user = await db.get_user_by_tg(q.from_user.id)
    orders = await db.get_orders(user["id"], current=current)
    if not orders:
        await q.message.edit_text(
            "🟢 Текущих заказов нет.\nЗагляните в каталог 🗂" if current
            else "📜 История пуста — заказов ещё не было.",
            reply_markup=back_kb("menu"),
        )
        await q.answer()
        return
    await q.message.edit_text(
        "🟢 <b>Текущие заказы</b>" if current else "📜 <b>История заказов</b>",
        reply_markup=history_kb(orders),
    )
    await q.answer()


@router.callback_query(OrderCB.filter(F.action == "current"))
async def cb_current(q: CallbackQuery):
    await _orders_list(q, current=True)


@router.callback_query(OrderCB.filter(F.action == "history"))
async def cb_history(q: CallbackQuery):
    await _orders_list(q, current=False)


@router.callback_query(OrderCB.filter(F.action == "item"))
async def order_detail(q: CallbackQuery, callback_data: OrderCB):
    user = await db.get_user_by_tg(q.from_user.id)
    order = await db.get_order(callback_data.oid)
    if not order or order["user_id"] != user["id"]:
        await q.answer("Заказ не найден", show_alert=True)
        return

    items = await db.get_order_items(order["id"])
    lines = [
        f"• {i['name']} × {i['qty']} = {float(i['price']) * i['qty']:.0f} ₽"
        for i in items
    ]
    created = order["created_at"]
    if isinstance(created, str):
        created = datetime.fromisoformat(created)

    await q.message.edit_text(
        f"🧾 Заказ <b>#{order['id']}</b>\n"
        f"Статус: {STATUS_RU.get(order['status'], order['status'])}\n"
        f"Создан: {created:%d.%m.%Y %H:%M}\n\n"
        + "\n".join(lines)
        + f"\n\n<b>Итого: {float(order['total']):.0f} ₽</b>",
        reply_markup=(
            back_kb("menu") if order["status"] != "new"
            else InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="💳 Оплатить с баланса",
                    callback_data=OrderCB(action="pay", oid=order["id"]).pack(),
                )
            ], [
                InlineKeyboardButton(text="⬅️ В меню", callback_data="menu"),
            ]])
        ),
    )
    await q.answer()
