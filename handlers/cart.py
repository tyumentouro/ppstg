from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import api_client as api
from config import ADMINS
from db import db
from keyboards import CartCB, cart_kb, pay_menu_kb, main_menu

router = Router()


async def render_cart(message, tg_id: int, edit: bool = False):
    user = await db.get_user_by_tg(tg_id)
    items = await db.get_cart(user["id"])
    if not items:
        text = "🛒 Корзина пуста.\nЗагляните в каталог: 🗂"
        kb = cart_kb([], empty=True)
    else:
        total = sum(float(i["price"]) * i["qty"] for i in items)
        lines = [f"• {i['name']} × {i['qty']} = {float(i['price']) * i['qty']:.0f} ₽"
                 for i in items]
        text = "🛒 <b>Корзина</b>\n\n" + "\n".join(lines) + f"\n\n<b>Итого: {total:.0f} ₽</b>"
        kb = cart_kb(items)
    if edit:
        await message.edit_text(text, reply_markup=kb)
    else:
        await message.answer(text, reply_markup=kb)


@router.message(F.text == "🛒 Корзина")
@router.callback_query(F.data == "cart")
async def open_cart(update, state: FSMContext):
    await state.clear()
    if isinstance(update, CallbackQuery):
        await render_cart(update.message, update.from_user.id, edit=True)
        await update.answer()
    else:
        await render_cart(update, update.from_user.id)


@router.callback_query(F.data == "noop")
async def noop(q: CallbackQuery):
    await q.answer()


@router.callback_query(CartCB.filter(F.action == "add"))
async def cart_add(q: CallbackQuery, callback_data: CartCB):
    item = await api.by_token(callback_data.pid)
    if not item:
        await q.answer("Товар уже недоступен", show_alert=True)
        return
    user = await db.get_user_by_tg(q.from_user.id)
    await db.add_to_cart(user["id"], item)
    await q.answer(f"«{item['name']}» в корзине 🛒")


@router.callback_query(CartCB.filter(F.action == "inc"))
async def cart_inc(q: CallbackQuery, callback_data: CartCB):
    user = await db.get_user_by_tg(q.from_user.id)
    await db.change_cart_qty(user["id"], callback_data.pid, +1)
    await render_cart(q.message, q.from_user.id, edit=True)
    await q.answer()


@router.callback_query(CartCB.filter(F.action == "dec"))
async def cart_dec(q: CallbackQuery, callback_data: CartCB):
    user = await db.get_user_by_tg(q.from_user.id)
    await db.change_cart_qty(user["id"], callback_data.pid, -1)
    await render_cart(q.message, q.from_user.id, edit=True)
    await q.answer()


@router.callback_query(CartCB.filter(F.action == "del"))
async def cart_del(q: CallbackQuery, callback_data: CartCB):
    user = await db.get_user_by_tg(q.from_user.id)
    await db.remove_cart_item(user["id"], callback_data.pid)
    await render_cart(q.message, q.from_user.id, edit=True)
    await q.answer("Удалено")


@router.callback_query(CartCB.filter(F.action == "clear"))
async def cart_clear(q: CallbackQuery):
    user = await db.get_user_by_tg(q.from_user.id)
    await db.clear_cart(user["id"])
    await render_cart(q.message, q.from_user.id, edit=True)
    await q.answer("Корзина очищена")


@router.callback_query(F.data == "menu")
async def to_menu(q: CallbackQuery, state: FSMContext):
    await state.clear()
    await q.message.answer("Главное меню 👇",
                           reply_markup=main_menu(q.from_user.id in ADMINS))
    await q.answer()


@router.callback_query(CartCB.filter(F.action == "checkout"))
async def checkout(q: CallbackQuery, state: FSMContext):
    user = await db.get_user_by_tg(q.from_user.id)
    items = await db.get_cart(user["id"])
    if not items:
        await q.answer("Корзина пуста", show_alert=True)
        return

    # Пересчёт цен по актуальным данным из api.php:
    # заказ фиксирует цену на момент оформления.
    fresh = {i["token"]: i for i in await api.fetch_items()}
    final_items, missing = [], []
    for it in items:
        f = fresh.get(it["token"])
        if f:
            final_items.append({
                "api_id": f["api_id"],
                "name": f["name"],
                "price": f["price"],
                "qty": it["qty"],
            })
        else:
            missing.append(it["name"])

    if not final_items:
        await q.answer("Товары из корзины больше недоступны", show_alert=True)
        return

    total = sum(i["price"] * i["qty"] for i in final_items)
    order_id = await db.create_order(user["id"], final_items, total)
    await db.clear_cart(user["id"])

    note = ""
    if missing:
        note = ("\n\n⚠️ Не найдено в актуальном каталоге и удалено из заказа: "
                + ", ".join(missing))
    await q.message.edit_text(
        f"🧾 Заказ <b>#{order_id}</b> создан на сумму <b>{total:.0f} ₽</b>.\n\n"
        f"Выберите способ оплаты — оплата списывается с вашего баланса:{note}",
        reply_markup=pay_menu_kb(order_id),
    )
    await q.answer()
