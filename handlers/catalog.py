import html
from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import api_client as api
from keyboards import CatCB, ProdCB, categories_kb, products_kb, product_kb, back_kb

router = Router()


@router.message(F.text == "🗂 Каталог")
@router.callback_query(F.data == "cats")
async def show_categories(update: Message | CallbackQuery, state: FSMContext):
    await state.clear()
    cats = await api.categories()
    text = "🗂 <b>Каталог</b>\n\nВыберите категорию:"
    if not cats:
        text = "Каталог временно недоступен. Попробуйте позже."
        kb = back_kb("menu")
    else:
        kb = categories_kb(cats)
    if isinstance(update, CallbackQuery):
        await update.message.edit_text(text, reply_markup=kb)
        await update.answer()
    else:
        await update.answer(text, reply_markup=kb)


@router.callback_query(CatCB.filter())
async def show_products(q: CallbackQuery, callback_data: CatCB):
    page, has_next = await api.products_by_category(callback_data.cat, callback_data.page)
    if not page:
        await q.answer("В этой категории пока пусто", show_alert=True)
        return
    await q.message.edit_text("Выберите товар:",
                              reply_markup=products_kb(page, callback_data.cat,
                                                       callback_data.page, has_next))
    await q.answer()


@router.callback_query(ProdCB.filter())
async def show_product(q: CallbackQuery, callback_data: ProdCB):
    p = await api.by_token(callback_data.pid)
    if not p:
        await q.answer("Товар не найден — обновите данные в админке", show_alert=True)
        return
    caption = (f"<b>{html.escape(p['name'])}</b>\n\n"
               f"💰 Цена: <b>{p['price']:.0f} ₽</b>\n"
               f"{html.escape(p['description'] or '')}")
    if p["photo_url"]:
        try:
            await q.message.answer_photo(p["photo_url"], caption=caption,
                                         reply_markup=product_kb(p))
            await q.answer()
            return
        except Exception:
            pass
    await q.message.answer(caption, reply_markup=product_kb(p))
    await q.answer()
