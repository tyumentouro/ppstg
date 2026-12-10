from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu(is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="🗂 Каталог"), KeyboardButton(text="🛒 Корзина")],
        [KeyboardButton(text="👤 Профиль"), KeyboardButton(text="ℹ️ О нас")],
    ]
    if is_admin:
        rows.append([KeyboardButton(text="🛠 Админ-панель")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


class CatCB(CallbackData, prefix="cat"):
    cat: str          # токен категории
    page: int = 0


class ProdCB(CallbackData, prefix="prod"):
    pid: str          # токен товара


class CartCB(CallbackData, prefix="cartop"):
    action: str       # inc / dec / del / clear / add / checkout
    pid: str = ""     # токен товара


class OrderCB(CallbackData, prefix="ord"):
    action: str       # pay / menu / topup / history / current / item
    oid: int = 0
    amount: float = 0.0


class PayCB(CallbackData, prefix="pay"):
    action: str       # stars / sbp
    amount: float = 0.0


class AdminCB(CallbackData, prefix="adm"):
    action: str
    tid: int = 0
    oid: int = 0
    status: str = ""


def back_kb(callback: str = "cats") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⬅️ Назад", callback_data=callback)
    ]])


def categories_kb(cats: list[tuple[str, str, int]]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for cat_token, name, cnt in cats:
        kb.button(text=f"{name} ({cnt})", callback_data=CatCB(cat=cat_token))
    kb.adjust(1)
    return kb.as_markup()


def products_kb(page: list[dict], cat_token: str, page_num: int,
                has_next: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for p in page:
        kb.button(text=f"{p['name'][:32]} — {p['price']:.0f} ₽", callback_data=ProdCB(pid=p["token"]))
    nav = []
    if page_num > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=CatCB(cat=cat_token, page=page_num - 1).pack()))
    if has_next:
        nav.append(InlineKeyboardButton(text="Ещё ➡️", callback_data=CatCB(cat=cat_token, page=page_num + 1).pack()))
    if nav:
        kb.row(*nav)
    kb.row(InlineKeyboardButton(text="⬅️ Категории", callback_data="cats"))
    return kb.as_markup()


def product_kb(p: dict) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="➕ В корзину",
                             callback_data=CartCB(action="add", pid=p["token"]).pack()),
    ], [
        InlineKeyboardButton(text="⬅️ Назад", callback_data="cats"),
    ]])


def cart_kb(items: list[dict], empty: bool = False) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for it in items:
        kb.button(text="➖", callback_data=CartCB(action="dec", pid=it["token"]))
        kb.button(text=f"  {it['qty']}  ", callback_data="noop")
        kb.button(text="➕", callback_data=CartCB(action="inc", pid=it["token"]))
        kb.button(text=f"❌ {it['name'][:22]}", callback_data=CartCB(action="del", pid=it["token"]))
    if not empty:
        kb.row(InlineKeyboardButton(text="✅ Оформить заказ", callback_data=CartCB(action="checkout").pack()))
        kb.row(InlineKeyboardButton(text="🗑 Очистить", callback_data=CartCB(action="clear").pack()))
    kb.row(InlineKeyboardButton(text="⬅️ В меню", callback_data="menu"))
    kb.adjust(3, 1)
    return kb.as_markup()


def pay_menu_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Оплатить с баланса", callback_data=OrderCB(action="pay", oid=order_id).pack())],
        [InlineKeyboardButton(text="💰 Пополнить баланс", callback_data=OrderCB(action="topup", oid=order_id).pack())],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")],
    ])


def sbp_done_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Я оплатил", callback_data="sbp_done")
    ]])


def history_kb(orders: list[dict]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    status_ru = {"new": "🆕 ожидает оплаты", "paid": "💰 оплачен",
                 "delivered": "📦 доставлен", "cancelled": "❌ отменён"}
    for o in orders:
        kb.button(text=f"Заказ #{o['id']} — {float(o['total']):.0f} ₽, {status_ru[o['status']]}",
                  callback_data=OrderCB(action="item", oid=o["id"]))
    kb.button(text="⬅️ В меню", callback_data="menu")
    kb.adjust(1)
    return kb.as_markup()


def admin_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Пополнить баланс", callback_data=AdminCB(action="addbal").pack())],
        [InlineKeyboardButton(text="💵 Заявки СБП", callback_data=AdminCB(action="sbp").pack())],
        [InlineKeyboardButton(text="📦 Заказы", callback_data=AdminCB(action="orders").pack())],
        [InlineKeyboardButton(text="🔄 Обновить данные из API", callback_data=AdminCB(action="sync").pack())],
        [InlineKeyboardButton(text="📊 Статистика", callback_data=AdminCB(action="stats").pack())],
    ])
