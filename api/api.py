import os

import aiohttp

API_URL = os.getenv("API_URL", "https://xn----7sbb4bbmfhfl3n.xn--p1ai/api.php")
API_SECRET = os.getenv("API_SECRET", "")


async def call(action: str, params: dict | None = None) -> dict:
    """Единая точка обращения к API сайта.

    Отправляет {"action": ..., "params": ...} на api.php и возвращает
    поле data из JSON-ответа. При ошибке поднимает RuntimeError,
    который обрабатывается в хендлерах бота.
    """
    if not API_SECRET:
        raise RuntimeError("Не задана переменная окружения API_SECRET")

    async with aiohttp.ClientSession() as session:
        async with session.post(
            API_URL,
            json={"action": action, "params": params or {}},
            headers={"X-API-Secret": API_SECRET},
            timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            data = await resp.json(content_type=None)
            if resp.status != 200 or not data.get("ok"):
                raise RuntimeError(
                    f"API error [{resp.status}]: {data.get('error', 'нет ответа')}"
                )
            return data.get("data")
