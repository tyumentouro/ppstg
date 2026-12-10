import hashlib
import json
import logging
import time

import aiohttp

from config import API_URL, API_PARAMS, API_CACHE_TTL

log = logging.getLogger("api")

# Ключи, по которым ищем поля в ответе API.
# Если формат у api.php другой — правьте эти множества (одно место).
K_ID = {"id", "product_id", "uid", "code", "article", "артикул", "ид"}
K_NAME = {"name", "title", "product_name", "название"}
K_PRICE = {"price", "cost", "price_rub", "amount", "цена"}
K_DESC = {"description", "desc", "text", "detail", "описание"}
K_PHOTO = {"photo", "image", "img", "picture", "image_url", "photo_url", "фото", "картинка"}
K_CAT = {"category", "category_name", "group", "type", "категория"}
LIST_KEYS = {"items", "products", "goods", "data", "results", "list", "товары"}

_cache: dict = {"ts": 0.0, "items": []}


def token(text: str) -> str:
    """Короткий стабильный идентификатор товара/категории для callback-кнопок."""
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:16]


def _find(item: dict, keys: set):
    for k in item:
        if k.lower() in keys:
            return item[k]
    return None


def extract_items(payload) -> list[dict]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for k in LIST_KEYS:
            if k in payload and isinstance(payload[k], list):
                return [x for x in payload[k] if isinstance(x, dict)]
        vals = [v for v in payload.values() if isinstance(v, dict)]
        if vals:
            return vals
    return []


def norm_item(raw: dict) -> dict | None:
    api_id = _find(raw, K_ID)
    name = _find(raw, K_NAME)
    if api_id is None or not name:
        return None
    try:
        price = float(str(_find(raw, K_PRICE) or 0)
                      .replace(" ", "").replace(",", ".").rstrip("₽руб."))
    except ValueError:
        price = 0.0
    category = str(_find(raw, K_CAT) or "Прочее").strip() or "Прочее"
    return {
        "api_id": str(api_id),
        "token": token(str(api_id)),
        "name": str(name).strip(),
        "price": price,
        "description": str(_find(raw, K_DESC) or ""),
        "photo_url": str(_find(raw, K_PHOTO) or ""),
        "category": category,
    }


async def fetch_items(force: bool = False) -> list[dict]:
    """Живой запрос к api.php (который отдаёт данные из БД сайта).

    Ответ держится в кеше API_CACHE_TTL секунд, чтобы не грузить сайт на каждый клик.
    force=True — игнорировать кеш (кнопка обновления в админке).
    При ошибке API отдаём последний удачный ответ, если он был.
    """
    now = time.monotonic()
    if not force and _cache["items"] and now - _cache["ts"] < API_CACHE_TTL:
        return _cache["items"]

    async with aiohttp.ClientSession() as s:
        async with s.get(API_URL, params=API_PARAMS,
                         timeout=aiohttp.ClientTimeout(total=60)) as r:
            r.raise_for_status()
            text = await r.text()

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        log.error("API вернул не-JSON: %s...", text[:300])
        return _cache["items"]

    items = [norm for raw in extract_items(payload) if (norm := norm_item(raw))]
    if not items:
        sample = items or (payload[:1] if isinstance(payload, list) else payload)
        log.error("В ответе API не найден список товаров. Пример: %s", str(sample)[:500])
        return _cache["items"]

    if log.isEnabledFor(logging.INFO):
        log.info("Первый элемент API: %s", str(items[0])[:500])

    _cache["ts"] = now
    _cache["items"] = items
    return items


async def categories() -> list[tuple[str, str, int]]:
    items = await fetch_items()
    counts: dict[str, int] = {}
    order: list[str] = []
    for i in items:
        if i["category"] not in counts:
            order.append(i["category"])
            counts[i["category"]] = 0
        counts[i["category"]] += 1
    return [(token(c), c, counts[c]) for c in order]


async def products_by_category(cat_token: str, page: int = 0, per_page: int = 10):
    items = await fetch_items()
    prods = [i for i in items if token(i["category"]) == cat_token]
    chunk = prods[page * per_page:(page + 1) * per_page]
    return chunk, (page + 1) * per_page < len(prods)


async def by_token(pid_token: str) -> dict | None:
    items = await fetch_items()
    return next((i for i in items if i["token"] == pid_token), None)
