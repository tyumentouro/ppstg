import math

from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, Message, LabeledPrice,
                           PreCheckoutQuery, InlineKeyboardMarkup, InlineKeyboardButton)

from config import ADMINS, SBP_RECIPIENT, SBP_PHONE, SBP_BANK, STAR_RATE
from db import db
from keyboards import OrderCB, PayCB, back_kb, sbp_done_kb

router = Router()

# Незавершённые заявки СБП: tg_id -> сумма
SBP_AMOUNTS: dict[int, float] = {}

MIN_TOPUP = 50.0


class TopUp(StatesGroup):
    amount = State()


# ---------- Пополнение: ввод суммы ----------
@router.callback_query(F.data == "topup_start")
@router.callback_query(OrderCB.filter(F.action == "topup"))
async def topup_start(q: CallbackQuery, state: FSMContext):
    await state.set_state(TopUp.amount)
    await q.message.edit_text(
        "💰 <b>Пополнение баланса</b>\n\n"
        f"Введите сумму в рублях (минимум {MIN_TOPUP:.0f} ₽):",
        reply_markup=back_kb("menu"),
    )
    await q.answer()


@router.message(TopUp.amount, F.text)
async def topup_amount(message: Message, state: FSMContext):
    text = message.text.strip().replace(",", ".").replace("₽", "")
    try:
        amount = float(text)
    except ValueError:
        await message.answer("Введите, пожалуйста, число. Например: <code>500</code>")
        return
    if amount < MIN_TOPUP:
        await message.answer(f"Минимальная сумма пополнения — {MIN_TOPUP:.0f} ₽.")
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏦 Через СБП",
                              callback_data=PayCB(action="sbp", amount=amount).pack())],
        [InlineKeyboardButton(text="⭐️ Telegram Stars",
                              callback_data=PayCB(action="stars", amount=amount).pack())],
        [InlineKeyboardButton(text="⬅️ Отмена", callback_data="menu")],
    ])
    await state.clear()
    await message.answer(
        f"Сумма: <b>{amount:.0f} ₽</b>. Выберите способ пополнения:",
        reply_markup=kb,
    )


# ---------- Telegram Stars ----------
@router.callback_query(PayCB.filter(F.action == "stars"))
async def stars_invoice(q: CallbackQuery, callback_data: PayCB):
    stars = math.ceil(callback_data.amount / STAR_RATE)
    await q.message.bot.send_invoice(
        chat_id=q.from_user.id,
        title="Пополнение баланса",
        description=f"Пополнение на {callback_data.amount:.0f} ₽ (~{stars} ⭐️)",
        payload=f"topup:{q.from_user.id}:{callback_data.amount:.0f}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label="Пополнение баланса", amount=stars)],
    )
    await q.answer()


@router.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    await q.answer(ok=True)


@router.message(F.successful_payment)
async def on_successful_payment(message: Message, bot: Bot):
    sp = message.successful_payment
    if not sp.invoice_payload.startswith("topup:"):
        return
    amount_s = sp.invoice_payload.split(":")[2]
    try:
        amount = float(amount_s)
    except (ValueError, IndexError):
        amount = sp.total_amount * STAR_RATE

    user = await db.get_user_by_tg(message.from_user.id)
    await db.credit_balance(user["id"], amount, "topup_stars",
                            comment=f"{sp.total_amount} XTR")
    await message.answer(
        f"✅ Баланс пополнен на <b>{amount:.0f} ₽</b> (списано {sp.total_amount} ⭐️)."
    )
    for admin_id in ADMINS:
        try:
            await bot.send_message(
                admin_id,
                f"⭐️ Пополнение через Stars: "
                f"{message.from_user.full_name} (<code>{message.from_user.id}</code>) — "
                f"{amount:.0f} ₽",
            )
        except Exception:
            pass


# ---------- СБП: реквизиты и заявка ----------
@router.callback_query(PayCB.filter(F.action == "sbp"))
async def sbp_info(q: CallbackQuery, callback_data: PayCB):
    if not (SBP_PHONE or SBP_RECIPIENT):
        await q.message.edit_text(
            "⚠️ Реквизиты СБП пока не настроены. Скоро всё появится!",
            reply_markup=back_kb("menu"),
        )
        await q.answer()
        return

    SBP_AMOUNTS[q.from_user.id] = callback_data.amount
    await q.message.edit_text(
        "🏦 <b>Перевод через СБП</b>\n\n"
        f"Получатель: <b>{SBP_RECIPIENT}</b>\n"
        f"Телефон/счёт: <code>{SBP_PHONE}</code>\n"
        f"Банк: <b>{SBP_BANK}</b>\n"
        f"Сумма: <b>{callback_data.amount:.0f} ₽</b>\n\n"
        f"В комментарии к переводу укажите ваш ID: <code>{q.from_user.id}</code>\n\n"
        "После перевода нажмите «Я оплатил» — владелец подтвердит платёж, "
        "и баланс пополнится.",
        reply_markup=sbp_done_kb(),
    )
    await q.answer()


@router.callback_query(F.data == "sbp_done")
async def sbp_done(q: CallbackQuery, bot: Bot):
    amount = SBP_AMOUNTS.pop(q.from_user.id, None)
    if amount is None:
        await q.answer("Сначала выберите сумму пополнения", show_alert=True)
        return

    user = await db.get_user_by_tg(q.from_user.id)
    tid = await db.credit_balance(user["id"], amount, "topup_sbp",
                                  comment=f"tg_id={q.from_user.id}", status="pending")

    await q.message.edit_text(
        "✅ Заявка отправлена. Как только владелец подтвердит перевод, "
        "баланс пополнится — вы получите уведомление.",
        reply_markup=back_kb("menu"),
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"txok:{tid}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"txno:{tid}"),
    ]])
    for admin_id in ADMINS:
        try:
            await bot.send_message(
                admin_id,
                f"💵 Заявка на пополнение СБП #{tid}\n"
                f"Пользователь: {q.from_user.full_name} (<code>{q.from_user.id}</code>)\n"
                f"Сумма: <b>{amount:.0f} ₽</b>\n"
                f"ID в комментарии перевода: <code>{q.from_user.id}</code>",
                reply_markup=kb,
            )
        except Exception:
            pass
    await q.answer()


# ---------- Оплата заказа с баланса ----------
@router.callback_query(OrderCB.filter(F.action == "pay"))
async def pay_with_balance(q: CallbackQuery, callback_data: OrderCB, bot: Bot):
    order = await db.get_order(callback_data.oid)
    user = await db.get_user_by_tg(q.from_user.id)
    if not order or order["user_id"] != user["id"]:
        await q.answer("Заказ не найден", show_alert=True)
        return
    if order["status"] != "new":
        await q.answer("Заказ уже оплачен или закрыт", show_alert=True)
        return

    total = float(order["total"])
    if float(user["balance"]) < total:
        await q.answer(
            f"Недостаточно средств: на балансе {float(user['balance']):.0f} ₽, "
            f"нужно {total:.0f} ₽. Пополните баланс через профиль.",
            show_alert=True,
        )
        return

    ok = await db.spend_balance(user["id"], total, comment=f"Оплата заказа #{order['id']}")
    if not ok:
        await q.answer("Ошибка списания, попробуйте ещё раз", show_alert=True)
        return

    await db.pay_order(order["id"])
    await q.message.edit_text(
        f"✅ Заказ <b>#{order['id']}</b> оплачен на {total:.0f} ₽.\n"
        f"Остаток на балансе: <b>{float(user['balance']) - total:.2f} ₽</b>.\n\n"
        "Спасибо за покупку!",
        reply_markup=back_kb("menu"),
    )
    for admin_id in ADMINS:
        try:
            await bot.send_message(
                admin_id,
                f"🧾 Оплачен заказ #{order['id']} — {total:.0f} ₽ "
                f"(<code>{q.from_user.id}</code>)",
            )
        except Exception:
            pass
    await q.answer("Оплачено ✅")
