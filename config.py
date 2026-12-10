import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")

def _admins(v: str) -> list[int]:
    return [int(x) for x in v.replace(" ", "").split(",") if x.strip().isdigit()]

ADMINS = _admins(os.getenv("ADMINS", ""))

MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_USER = os.getenv("MYSQL_USER", "root")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DB = os.getenv("MYSQL_DB", "polyana_shop")

# Запрос к API сайта: каталог приходит отсюда целиком
API_URL = os.getenv("API_URL", "http://xn----7sbb4bbmfhfl3n.xn--p1ai/api.php")

def _params(v: str) -> dict:
    return dict(p.split("=", 1) for p in v.split("&") if "=" in p)

# Параметры запроса, если нужны: API_PARAMS=action=products&key=xxx
API_PARAMS = _params(os.getenv("API_PARAMS", ""))
# Сколько секунд бот держит ответ API в памяти, не дёргая его заново
API_CACHE_TTL = int(os.getenv("API_CACHE_TTL", "120"))

SITE_URL = os.getenv("SITE_URL", "https://поляна-парк.рф")

SBP_RECIPIENT = os.getenv("SBP_RECIPIENT", "")
SBP_PHONE = os.getenv("SBP_PHONE", "")
SBP_BANK = os.getenv("SBP_BANK", "")

STAR_RATE = int(os.getenv("STAR_RATE", "7"))
