import logging

from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMINS
from db import db
from api_client import fetch_items, categories
from keyboards import AdminCB, admin_main_kb

log = logging.getLogger("admin")
router = Router()

STATUS_RU = {
    "new": "🆕 ожидает оплаты",
    "paid": "💰 оплачен",
    "delivered": "📦 доставлен",
    "cancelled": "❌ отменён",
}


class AdminAdd(StatesGroup):
    user_id = State()
    amount = State()


@router.message(F.text == "🛠 Админ-панель")
async def admin_panel(message: Message):
    if message.from_user.id not in ADMINS:
        return
    s = await db.stats()
    await message.answer(
        "🛠 <b>Админ-панель</b>\n\n"
        f"Пользователей: {s['users']}\n"
        f"Заказов: {s['orders']}\n"
        f"Выручка (оплачено): {float(s['revenue']):.0f} ₽",
        reply_markup=admin_main_kb(),
    )


# ---------- Ручное пополнение баланса ----------
@router.callback_query(AdminCB.filter(F.action == "addbal"))
async def addbal_start(q: CallbackQuery, state: FSMContext):
    await state.set_state(AdminAdd.user_id)
    await q.message.edit_text(
        "Отправьте ID пользователя (его tg_id) для пополнения:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="⬅️ Отмена", callback_data="adm_back"),
        ]]),
    )
    await q.answer()


@router.callback_query(F.data == "adm_back")
async def admin_back(q: CallbackQuery, state: FSMContext):
    await state.clear()
    await q.message.edit_text("🛠 Админ-панель", reply_markup=admin_main_kb())
    await q.answer()


@router.message(AdminAdd.user_id)
async def addbal_user(message: Message, state: FSMContext):
    if not message.text.strip().lstrip("-").isdigit():
        await message.answer("Нужен числовой ID, например <code>123456789</code>")
        return
    user = await db.get_user_by_tg(int(message.text.strip()))
    if not user:
        await message.answer("Пользователь с таким ID не найден в базе.")
        return
    await state.update_data(user_id=user["id"])
    await state.set_state(AdminAdd.amount)
    await message.answer(
        f"Найден: {user['name']} (баланс {float(user['balance']):.2f} ₽).\n"
        "Введите сумму пополнения в рублях:"
    )


@router.message(AdminAdd.amount)
async def addbal_amount(message: Message, state: FSMContext):
    text = message.text.strip().replace(",", ".")
    try:
        amount = float(text)
    except ValueError:
        await message.answer("Введите число, например <code>1000</code>")
        return
    data = await state.get_data()
    await db.credit_balance(data["user_id"], amount, "admin_add",
                            comment=f"Добавил админ {message.from_user.id}")
    user = await db.get_user(data["user_id"])
    await state.clear()
    await message.answer(
        f"✅ Баланс пользователя {user['name']} пополнен на {amount:.0f} ₽.\n"
        f"Новый баланс: <b>{float(user['balance']):.2f} ₽</b>"
    )
    try:
        await message.bot.send_message(
            user["tg_id"],
            f"💰 Администратор пополнил ваш баланс на <b>{amount:.0f} ₽</b>.",
        )
    except Exception:
        pass


# ---------- Заявки СБП ----------
@router.callback_query(AdminCB.filter(F.action == "sbp"))
async def sbp_list(q: CallbackQuery):
    rows = await db.pending_transactions("topup_sbp")
    if not rows:
        await q.message.edit_text(
            "Незавершённых заявок на пополнение нет.", reply_markup=admin_main_kb()
        )
        await q.answer()
        return
    for t in rows:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"txok:{t['id']}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"txno:{t['id']}"),
        ]])
        await q.message.answer(
            f"💵 Заявка #{t['id']} — {t['name']} (<code>{t['tg_id']}</code>)\n"
            f"Сумма: <b>{float(t['amount']):.0f} ₽</b>",
            reply_markup=kb,
        )
    await q.answer()


@router.callback_query(F.data.startswith("txok:"))
async def sbp_approve(q: CallbackQuery, bot: Bot):
    tid = int(q.data.split(":")[1])
    t = await db.get_transaction(tid)
    if not t or t["status"] != "pending":
        await q.answer("Заявка уже обработана", show_alert=True)
        return
    await db.set_transaction_status(tid, "done")
    await db.execute("UPDATE users SET balance = balance + %s WHERE id=%s",
                     float(t["amount"]), t["user_id"])
    await q.message.edit_text(f"✅ Заявка #{tid} подтверждена: +{float(t['amount']):.0f} ₽")
    user = await db.get_user(t["user_id"])
    try:
        await bot.send_message(user["tg_id"],
                               f"✅ Ваше пополнение на {float(t['amount']):.0f} ₽ подтверждено!")
    except Exception:
        pass
    await q.answer()


@router.callback_query(F.data.startswith("txno:"))
async def sbp_reject(q: CallbackQuery, bot: Bot):
    tid = int(q.data.split(":")[1])
    t = await db.get_transaction(tid)
    if not t or t["status"] != "pending":
        await q.answer("Заявка уже обработана", show_alert=True)
        return
    await db.set_transaction_status(tid, "rejected")
    await q.message.edit_text(f"❌ Заявка #{tid} отклонена")
    user = await db.get_user(t["user_id"])
    try:
        await bot.send_message(user["tg_id"],
                               f"❌ Пополнение на {float(t['amount']):.0f} ₽ не подтверждено. "
                               "Свяжитесь с администратором.")
    except Exception:
        pass
    await q.answer()


# ---------- Заказы ----------
@router.callback_query(AdminCB.filter(F.action == "orders"))
async def admin_orders(q: CallbackQuery):
    rows = await db.orders_for_admin()
    if not rows:
        await q.message.edit_text("Активных заказов нет.", reply_markup=admin_main_kb())
        await q.answer()
        return
    for o in rows[:10]:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="💰 Оплачен",
                                 callback_data=AdminCB(action="set", oid=o["id"], status="paid").pack()),
            InlineKeyboardButton(text="📦 Доставлен",
                                 callback_data=AdminCB(action="set", oid=o["id"], status="delivered").pack()),
            InlineKeyboardButton(text="❌ Отменить",
                                 callback_data=AdminCB(action="set", oid=o["id"], status="cancelled").pack()),
        ]])
        await q.message.answer(
            f"🧾 Заказ #{o['id']} — {float(o['total']):.0f} ₽ — {STATUS_RU[o['status']]}\n"
            f"Покупатель: <code>{o['tg_id']}</code>",
            reply_markup=kb,
        )
    await q.answer()


@router.callback_query(AdminCB.filter(F.action == "set"))
async def admin_set_status(q: CallbackQuery, callback_data: AdminCB, bot: Bot):
    await db.set_order_status(callback_data.oid, callback_data.status)
    await q.message.edit_text(
        f"Заказ #{callback_data.oid}: {STATUS_RU.get(callback_data.status, callback_data.status)}"
    )
    order = await db.get_order(callback_data.oid)
    user = await db.get_user(order["user_id"])
    try:
        await bot.send_message(user["tg_id"],
                               f"🧾 Статус заказа #{callback_data.oid}: "
                               f"{STATUS_RU.get(callback_data.status, callback_data.status)}")
    except Exception:
        pass
    await q.answer()


# ---------- Обновление данных из API ----------
@router.callback_query(AdminCB.filter(F.action == "sync"))
async def admin_sync(q: CallbackQuery):
    await q.answer("Запрашиваю api.php...")
    try:
        items = await fetch_items(force=True)
        cats = await categories()
        await q.message.answer(
            f"🔄 Данные получены из api.php: товаров {len(items)}, категорий {len(cats)}."
        )
    except Exception as e:
        log.exception("api fetch failed")
        await q.message.answer(f"⚠️ Не удалось получить данные: {e}")


# ---------- Статистика ----------
@router.callback_query(AdminCB.filter(F.action == "stats"))
async def admin_stats(q: CallbackQuery):
    s = await db.stats()
    await q.message.edit_text(
        f"📊 Пользователей: {s['users']}\nЗаказов: {s['orders']}\n"
        f"Выручка: {float(s['revenue']):.0f} ₽",
        reply_markup=admin_main_kb(),
    )
    await q.answer()
