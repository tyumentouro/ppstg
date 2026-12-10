import logging

from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMINS, SITE_URL
from db import db
from keyboards import main_menu

log = logging.getLogger("common")
router = Router()


@router.message(CommandStart())
async def start(message: Message):
    await db.get_or_create_user(
        message.from_user.id,
        message.from_user.full_name,
        message.from_user.username or "",
    )
    text = (
        f"Здравствуйте, {message.from_user.first_name}! 👋\n\n"
        "Добро пожаловать в магазин «Поляна Парк».\n"
        "Здесь можно посмотреть каталог, собрать корзину и оформить заказ "
        "с оплатой с внутреннего баланса.\n\n"
        f"Ваш ID: <code>{message.from_user.id}</code>"
    )
    await message.answer(text, reply_markup=main_menu(is_admin=message.from_user.id in ADMINS))


@router.message(F.text == "ℹ️ О нас")
async def about(message: Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🌐 Сайт поляна-парк.рф", url=SITE_URL)
    ]])
    await message.answer(
        "ℹ️ <b>О нас</b>\n\n"
        "«Поляна Парк» — наш официальный сайт: поляна-парк.рф. Там же актуальный "
        "каталог, цены и контакты.\n\n"
        "В этом боте:\n"
        "🗂 Каталог — товары прямо с сайта\n"
        "🛒 Корзина — соберите заказ\n"
        "👤 Профиль — баланс, текущие и прошлые заказы\n\n"
        "По любым вопросам напишите администратору.",
        reply_markup=kb,
    )
