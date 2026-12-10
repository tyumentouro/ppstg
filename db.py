import logging
import aiomysql
from config import MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DB

log = logging.getLogger("db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    tg_id BIGINT NOT NULL UNIQUE,
    name VARCHAR(128) DEFAULT '',
    username VARCHAR(64) DEFAULT '',
    balance DECIMAL(12,2) NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS cart_items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    token VARCHAR(32) NOT NULL,
    api_id VARCHAR(64) NOT NULL,
    name VARCHAR(190) NOT NULL,
    price DECIMAL(12,2) NOT NULL,
    photo_url VARCHAR(500) DEFAULT '',
    qty INT NOT NULL DEFAULT 1,
    UNIQUE KEY uq_user_token (user_id, token)
) CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS orders (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    total DECIMAL(12,2) NOT NULL DEFAULT 0,
    status ENUM('new','paid','delivered','cancelled') NOT NULL DEFAULT 'new',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    paid_at TIMESTAMP NULL,
    INDEX idx_user (user_id),
    INDEX idx_status (status)
) CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS order_items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    api_id VARCHAR(64) DEFAULT '',
    name VARCHAR(190) NOT NULL,
    price DECIMAL(12,2) NOT NULL,
    qty INT NOT NULL,
    INDEX idx_order (order_id)
) CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS transactions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    amount DECIMAL(12,2) NOT NULL,
    type ENUM('topup_sbp','topup_stars','admin_add','purchase') NOT NULL,
    status ENUM('pending','done','rejected') NOT NULL DEFAULT 'done',
    comment VARCHAR(255) DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_type_status (type, status)
) CHARACTER SET utf8mb4;
"""


class Database:
    def __init__(self):
        self.pool = None

    async def connect(self):
        self.pool = await aiomysql.create_pool(
            host=MYSQL_HOST, port=MYSQL_PORT, user=MYSQL_USER,
            password=MYSQL_PASSWORD, db=MYSQL_DB,
            autocommit=True, minsize=1, maxsize=10, charset="utf8mb4",
        )
        log.info("MySQL pool is up")

    async def close(self):
        if self.pool:
            self.pool.close()
            await self.pool.wait_closed()

    async def _run(self, sql, *args, fetchone=False, fetchall=False):
        async with self.pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute(sql, args)
                if fetchone:
                    return await cur.fetchone()
                if fetchall:
                    return await cur.fetchall()
                return cur.lastrowid

    async def execute(self, sql, *args):
        return await self._run(sql, *args)

    async def fetchone(self, sql, *args):
        return await self._run(sql, *args, fetchone=True)

    async def fetchall(self, sql, *args):
        return await self._run(sql, *args, fetchall=True)

    async def init_schema(self):
        await self.execute(SCHEMA)

    # ---------- users ----------
    async def get_or_create_user(self, tg_id: int, name: str = "", username: str = ""):
        await self.execute(
            "INSERT IGNORE INTO users (tg_id, name, username) VALUES (%s, %s, %s)",
            tg_id, name or "", username or "",
        )
        return await self.fetchone("SELECT * FROM users WHERE tg_id=%s", tg_id)

    async def get_user_by_tg(self, tg_id: int):
        return await self.fetchone("SELECT * FROM users WHERE tg_id=%s", tg_id)

    async def get_user(self, user_id: int):
        return await self.fetchone("SELECT * FROM users WHERE id=%s", user_id)

    # ---------- cart ----------
    async def add_to_cart(self, user_id: int, item: dict):
        await self.execute(
            """INSERT INTO cart_items (user_id, token, api_id, name, price, photo_url, qty)
               VALUES (%s, %s, %s, %s, %s, %s, 1)
               ON DUPLICATE KEY UPDATE qty = qty + 1""",
            user_id, item["token"], item["api_id"], item["name"][:190],
            item["price"], item["photo_url"],
        )

    async def get_cart(self, user_id: int):
        return await self.fetchall(
            "SELECT * FROM cart_items WHERE user_id=%s ORDER BY id", user_id
        )

    async def change_cart_qty(self, user_id: int, cart_token: str, delta: int):
        row = await self.fetchone(
            "SELECT id, qty FROM cart_items WHERE user_id=%s AND token=%s",
            user_id, cart_token,
        )
        if not row:
            return
        new_qty = row["qty"] + delta
        if new_qty <= 0:
            await self.execute("DELETE FROM cart_items WHERE id=%s", row["id"])
        else:
            await self.execute("UPDATE cart_items SET qty=%s WHERE id=%s", new_qty, row["id"])

    async def remove_cart_item(self, user_id: int, cart_token: str):
        await self.execute("DELETE FROM cart_items WHERE user_id=%s AND token=%s",
                           user_id, cart_token)

    async def clear_cart(self, user_id: int):
        await self.execute("DELETE FROM cart_items WHERE user_id=%s", user_id)

    # ---------- orders ----------
    async def create_order(self, user_id: int, items: list[dict], total: float) -> int:
        async with self.pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "INSERT INTO orders (user_id, total) VALUES (%s, %s)", user_id, total
                )
                order_id = cur.lastrowid
                for it in items:
                    await cur.execute(
                        """INSERT INTO order_items (order_id, api_id, name, price, qty)
                           VALUES (%s, %s, %s, %s, %s)""",
                        order_id, it["api_id"], it["name"], it["price"], it["qty"],
                    )
        return order_id

    async def pay_order(self, order_id: int):
        await self.execute(
            "UPDATE orders SET status='paid', paid_at=NOW() WHERE id=%s AND status='new'",
            order_id,
        )

    async def set_order_status(self, order_id: int, status: str):
        await self.execute("UPDATE orders SET status=%s WHERE id=%s", status, order_id)

    async def get_orders(self, user_id: int, current: bool = False):
        if current:
            sql = ("SELECT * FROM orders WHERE user_id=%s AND status IN ('new','paid') "
                   "ORDER BY id DESC LIMIT 20")
        else:
            sql = "SELECT * FROM orders WHERE user_id=%s ORDER BY id DESC LIMIT 50"
        return await self.fetchall(sql, user_id)

    async def get_order(self, order_id: int):
        return await self.fetchone("SELECT * FROM orders WHERE id=%s", order_id)

    async def get_order_items(self, order_id: int):
        return await self.fetchall("SELECT * FROM order_items WHERE order_id=%s", order_id)

    async def orders_for_admin(self, statuses=("new", "paid")):
        ph = ",".join(["%s"] * len(statuses))
        return await self.fetchall(
            f"""SELECT o.*, u.tg_id FROM orders o JOIN users u ON u.id=o.user_id
                WHERE o.status IN ({ph}) ORDER BY o.id DESC LIMIT 30""",
            *statuses,
        )

    # ---------- balance / transactions ----------
    async def credit_balance(self, user_id: int, amount: float, ttype: str,
                             comment: str = "", status: str = "done") -> int:
        tid = await self.execute(
            "INSERT INTO transactions (user_id, amount, type, status, comment) "
            "VALUES (%s, %s, %s, %s, %s)",
            user_id, amount, ttype, status, comment,
        )
        if status == "done":
            await self.execute("UPDATE users SET balance = balance + %s WHERE id=%s",
                               amount, user_id)
        return tid

    async def spend_balance(self, user_id: int, amount: float, comment: str) -> bool:
        row = await self.fetchone("SELECT balance FROM users WHERE id=%s", user_id)
        if not row or float(row["balance"]) < amount:
            return False
        await self.execute("UPDATE users SET balance = balance - %s WHERE id=%s",
                           amount, user_id)
        await self.execute(
            "INSERT INTO transactions (user_id, amount, type, status, comment) "
            "VALUES (%s, %s, 'purchase', 'done', %s)",
            user_id, -amount, comment,
        )
        return True

    async def get_transaction(self, tid: int):
        return await self.fetchone("SELECT * FROM transactions WHERE id=%s", tid)

    async def set_transaction_status(self, tid: int, status: str):
        await self.execute("UPDATE transactions SET status=%s WHERE id=%s", status, tid)

    async def pending_transactions(self, ttype: str = "topup_sbp"):
        return await self.fetchall(
            """SELECT t.*, u.tg_id, u.name FROM transactions t
               JOIN users u ON u.id = t.user_id
               WHERE t.type=%s AND t.status='pending' ORDER BY t.id""",
            ttype,
        )

    # ---------- stats ----------
    async def stats(self):
        return {
            "users": (await self.fetchone("SELECT COUNT(*) c FROM users"))["c"],
            "orders": (await self.fetchone("SELECT COUNT(*) c FROM orders"))["c"],
            "revenue": (await self.fetchone(
                "SELECT COALESCE(SUM(total),0) s FROM orders WHERE status IN ('paid','delivered')"
            ))["s"],
        }


db = Database()
