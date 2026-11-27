import asyncio
import base64
import gzip
import hashlib
import hmac
import io
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple
from zoneinfo import ZoneInfo

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except Exception:  # psycopg2 faqat PostgreSQL uchun kerak
    psycopg2 = None
    RealDictCursor = None

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart, Filter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    TelegramObject,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dotenv import load_dotenv
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

load_dotenv(override=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("nazoratchibot")

# =====================================================================
# Sozlamalar
# =====================================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CONTROLLER_LOGIN = os.getenv("CONTROLLER_LOGIN", "").strip()
CONTROLLER_PASSWORD = os.getenv("CONTROLLER_PASSWORD", "").strip()
BOSS_LOGIN = os.getenv("RAHBAR_LOGIN", "").strip()
ADMIN_LOGIN = os.getenv("ADMIN_LOGIN", "").strip()  # /admin paneli (amallarni orqaga qaytarish)
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()
BOSS_PASSWORD = os.getenv("RAHBAR_PASSWORD", "").strip()
_owner = os.getenv("OWNER_ID", "").strip()
OWNER_ID = int(_owner) if _owner.isdigit() else 0  # bot egasining Telegram ID si (xabarlar uchun; Rahbar bo'limiga u ham parol bilan kiradi)
# Filial parollarini shifrlash kaliti (setup.py yaratadi). Bo'lmasa BOT_TOKEN dan hosil qilinadi.
SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
# Harakatsizlikdan keyin avtomatik chiqarish: nazoratchi/rahbar (soat, 0 = o'chiq) va admin (daqiqa)
SESSION_IDLE_HOURS = float(os.getenv("SESSION_IDLE_HOURS", "12") or 0)
ADMIN_IDLE_MINUTES = float(os.getenv("ADMIN_IDLE_MINUTES", "60") or 0)
FIX_DAYS = int(os.getenv("FIX_DAYS", "30"))  # filial necha kunlik sotuvini tuzatishni so'ray oladi
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))
DB_PATH = Path(os.getenv("SQLITE_PATH", "bot.db"))
TZ = ZoneInfo(os.getenv("TZ_NAME", "Asia/Tashkent"))
DAILY_REPORT_HOUR = int(os.getenv("DAILY_REPORT_HOUR", "21"))  # rahbarga kunlik hisobot soati (0-23, -1 = o'chiq)
BACKUP_HOUR = int(os.getenv("BACKUP_HOUR", "23"))  # rahbarga kunlik zaxira nusxa soati (0-23, -1 = o'chiq)
REMINDER_WEEKDAY = int(os.getenv("REMINDER_WEEKDAY", "0"))  # haftalik qarz eslatmasi kuni (0=Dushanba ... 6=Yakshanba)
# Filiallar zakas bera oladigan kunlar (0=Dushanba ... 6=Yakshanba). Standart: har kuni (yetkazish faqat shanba)
ORDER_DAYS = {int(x) for x in os.getenv("ORDER_DAYS", "0,1").replace(" ", "").split(",") if x.isdigit() and int(x) < 7}
REMINDER_HOUR = int(os.getenv("REMINDER_HOUR", "10"))  # haftalik qarz eslatmasi soati (-1 = o'chiq)
# SMS (TTZ 3.7, 9): hozircha Eskiz.uz qo'llab-quvvatlanadi. SMS_PROVIDER bo'sh bo'lsa SMS o'chiq (jurnalga «o'chiq» yoziladi).
SMS_PROVIDER = os.getenv("SMS_PROVIDER", "").strip().lower()
ESKIZ_EMAIL = os.getenv("ESKIZ_EMAIL", "").strip()
ESKIZ_PASSWORD = os.getenv("ESKIZ_PASSWORD", "").strip()
ESKIZ_URL = os.getenv("ESKIZ_URL", "https://notify.eskiz.uz/api").rstrip("/")
SMS_FROM = os.getenv("SMS_FROM", "4546").strip()
SMS_TEMPLATE = os.getenv("SMS_TEMPLATE", "Hurmatli filial! {sana} kuni siz {summa} so'm to'lov qildingiz. "
                                         "Qolgan qarzingiz: {qarz} so'm.")
# Telegram hisobotlari qo'shimcha qabul qiluvchilari (guruh/kanal ID lari, vergul bilan). Rahbarlar avtomatik oladi.
REPORT_CHAT_IDS = [int(x) for x in os.getenv("REPORT_CHAT_IDS", "").replace(" ", "").split(",") if x.lstrip("-").isdigit()]

MAX_LOGIN_ATTEMPTS = 5
LOGIN_BLOCK_SECONDS = 15 * 60
MIN_PASSWORD_LEN = 6
TG_LIMIT = 4000
MONEY_FORMAT = '#,##0 "so\'m"'

# Boshlang'ich filiallar (faqat birinchi ishga tushishda bazaga yoziladi). Keyin filiallar
# Rahbar -> «🏢 Filiallarni boshqarish» orqali qo'shiladi / nomi o'zgartiriladi.
DEFAULT_FILIALS = [
    "1-Niyozbosh", "2-Xalqabod", "3-Gulbahor", "4-Kasblar", "5-Kids1",
    "6-Kids2", "8-Olmazor", "9-Chinoz", "12-Qo’rg’oncha", "13-Kids 3",
]
# Kitoblar katalogi (fan -> darajalar). Zakas va Chiqim/Kirim hisobotlari shu ro'yxat bo'yicha.
# Birinchi ishga tushishda bazaga yoziladi (bor bo'lsa takrorlanmaydi). Omborda bo'lishi shart emas.
BOOK_CATALOG = [
    ("ENGLISH", ["BEGINNER", "ELEMENTRY", "PRE-INTERMADIATE", "INTERMADIATE", "UPPER-INTERMADIATE", "ADVANCED",
                 "PRE-IELTS WRITING-SPEAKING", "PRE-IELTS LISTENING-READING"]),
    ("RUS TILI", ["RUS TILI A1", "RUS TILI A2", "RUS TILI B1", "RUS TILI B2", "RUS TILI C1"]),
    ("KOREYS TILI", ["KOREYS TILI"]),
    ("HAMSHIRALIK", ["HAMSHIRALIK"]),
    ("IT-DASTURLASH", ["IT-DASTURLASH"]),
    ("ROUND UP (STATER)", ["ROUND UP (STATER)"]),
    ("ESSENTIAL", ["ESSENTIAL"]),
    ("ARAB TILI", ["ARAB TILI"]),
]
SEED_CATALOG = os.getenv("SEED_CATALOG", "1").strip() != "0"
FILIALS: list = list(DEFAULT_FILIALS)  # faol filiallar (bazadan yangilanadi: reload_filials)
FILIAL_IDS: dict = {}  # nom -> id

MONTHS_UZ = [
    (1, "Yanvar"), (2, "Fevral"), (3, "Mart"), (4, "Aprel"), (5, "May"), (6, "Iyun"),
    (7, "Iyul"), (8, "Avgust"), (9, "Sentabr"), (10, "Oktabr"), (11, "Noyabr"), (12, "Dekabr"),
]
MONTH_LABEL_TO_NUM = {f"📅 {name}": num for num, name in MONTHS_UZ}

ROLE_FILIAL, ROLE_CTRL, ROLE_BOSS, ROLE_ADMIN = "filial", "controller", "boss", "admin"
ROLE_NAMES = {ROLE_FILIAL: "Filial", ROLE_CTRL: "Nazoratchi", ROLE_BOSS: "Rahbar", ROLE_ADMIN: "Admin"}

# =====================================================================
# Tugma matnlari
# =====================================================================
BTN_FILIALS, BTN_CTRL, BTN_BOSS = "🏢 Filiallar", "👮 Nazoratchi", "👔 Rahbar"
ROLE_BUTTONS = {BTN_FILIALS: ROLE_FILIAL, BTN_CTRL: ROLE_CTRL, BTN_BOSS: ROLE_BOSS}
BTN_EXIT, BTN_BACK = "🚪 Chiqish", "⬅️ Orqaga"

# Filial
BTN_F_BOOKS, BTN_F_SELL, BTN_F_DEBT = "📚 Mening kitoblarim", "🛍 Kitob sotish", "💳 Mening qarzim"
BTN_F_TODAY = "📊 Bugungi hisobot"
BTN_AKT, BTN_F_HIST = "📑 Akt sverka", "🧾 Sotuvlar tarixi"
BTN_F_ORDER, BTN_F_ORDERS = "🛒 Kitob zakas qilish", "📋 Zakaslarim"
FILIAL_MENU = [BTN_F_BOOKS, BTN_F_SELL, BTN_F_ORDER, BTN_F_ORDERS, BTN_F_DEBT, BTN_F_TODAY, BTN_F_HIST, BTN_AKT, BTN_EXIT]

# Nazoratchi
BTN_C_BOOKS, BTN_C_GIVE, BTN_C_RETURN = "📚 Kitoblar", "🚚 Kitob sotish", "↩️ Filialdan qaytarish"
BTN_C_PAY, BTN_C_STOCK, BTN_C_FILIALS = "💳 Qarzni to'lash", "📦 Ombor", "🏢 Filiallar holati"
OLD_BTN_C_PAY = "💵 Pul qabul qilish"  # eski klaviaturasi qolgan foydalanuvchilar uchun (endi Qarzni to'lash ochiladi)
BTN_REPORTS = "📊 Hisobotlar"
BTN_C_ORDERS = "🛒 Zakaslar"
BTN_C_FIX, BTN_C_LOGINS = "✏️ Xatoni to'g'rilash", "🔑 Filial parollari"
BTN_C_UNDO = "❎ Amalni bekor qilish"
CTRL_MENU = [BTN_C_BOOKS, BTN_C_ORDERS, BTN_C_FIX, BTN_C_UNDO, BTN_C_GIVE, BTN_C_RETURN, BTN_C_PAY, BTN_C_STOCK, BTN_C_FILIALS, BTN_C_LOGINS,
             BTN_REPORTS, BTN_AKT, BTN_EXIT]

BTN_BOOK_CREATE, BTN_LEVEL_CREATE, BTN_PRICE = "➕ Kitob yaratish", "➕ Daraja yaratish", "💰 Narx qo'yish"
BTN_BOOK_EDIT, BTN_LEVEL_EDIT = "✏️ Kitob nomini o'zgartirish", "✏️ Daraja nomini o'zgartirish"
BTN_BOOK_DELETE, BTN_LEVEL_DELETE = "🗄 Kitobni arxivlash", "🗄 Darajani arxivlash"
BTN_ARCHIVE, BTN_PRICE_HIST = "♻️ Arxivdan qaytarish", "🧾 Narx tarixi"
BTN_STOCK_ADD, BTN_STOCK_VIEW = "📥 Omborga kitob qo'shish", "📦 Kitoblar ombori"
BOOK_MENU = [BTN_BOOK_CREATE, BTN_LEVEL_CREATE, BTN_PRICE, BTN_STOCK_ADD, BTN_BOOK_EDIT, BTN_LEVEL_EDIT,
             BTN_BOOK_DELETE, BTN_LEVEL_DELETE, BTN_ARCHIVE, BTN_PRICE_HIST, BTN_STOCK_VIEW, BTN_BACK]

BTN_XLS_DAY, BTN_XLS_MONTH, BTN_XLS_ALL = "📩 Kunlik Excel", "📅 Oylik Excel", "📊 Umumiy Excel"
BTN_XLS_CHIQIM, BTN_XLS_KIRIM = "🧾 Chiqim: sotilgan kitoblar", "📥 Kirim: sotib olingan kitoblar"
REPORT_MENU = [BTN_XLS_CHIQIM, BTN_XLS_KIRIM, BTN_XLS_DAY, BTN_XLS_MONTH, BTN_XLS_ALL, BTN_BACK]

# Rahbar
BTN_B_TODAY, BTN_B_DEBTORS, BTN_B_STOCK = "📊 Bugungi natija", "💳 Qarzdor filiallar", "📦 Kitoblar qoldig'i"
BTN_B_FILIAL, BTN_B_TOTAL, BTN_B_LOGINS = "🏢 Filial bo'yicha", "📈 Umumiy natija", "🔑 Filial loginlari"
BTN_B_FMANAGE = "🏢 Filiallarni boshqarish"
BTN_B_CTRLS, BTN_B_BACKUP = "👮 Nazoratchilar", "💾 Zaxira nusxa"

# Admin (/admin): xato yoki o'zgargan amallarni orqaga qaytarish
BTN_A_SALE, BTN_A_GIVE = "🛍 Sotuvni bekor qilish (kitob qaytdi)", "🚚 Berishni bekor qilish"
BTN_A_RET, BTN_A_PAY = "↩️ Qaytarishni bekor qilish", "💳 To'lovni bekor qilish / tuzatish"
BTN_A_STOCK, BTN_A_LOG = "📥 Ombor kirimini bekor qilish", "📜 Bekor qilishlar tarixi"
BTN_A_XLS, BTN_A_ORDERS = "📊 Amallar jurnali (Excel)", "🛒 Zakaslar "
BTN_A_FILIALS = "🏢 Filiallar va loginlar"
ADMIN_MENU = [BTN_A_FILIALS, BTN_A_ORDERS, BTN_A_SALE, BTN_A_GIVE, BTN_A_RET, BTN_A_PAY, BTN_A_STOCK, BTN_A_LOG, BTN_A_XLS, BTN_EXIT]
BOSS_MENU = [BTN_B_TODAY, BTN_B_DEBTORS, BTN_B_STOCK, BTN_B_FILIAL, BTN_B_TOTAL, BTN_REPORTS, BTN_AKT,
             BTN_B_FMANAGE, BTN_B_LOGINS, BTN_B_CTRLS, BTN_B_BACKUP, BTN_EXIT]

# Hamma menyu tugmalari: summa/son/nom kutilayotganda bosilsa, kiritma sifatida emas, tugma sifatida ishlanadi
MENU_TEXTS = set(FILIAL_MENU + CTRL_MENU + BOOK_MENU + REPORT_MENU + BOSS_MENU + ADMIN_MENU +
                 list(ROLE_BUTTONS) + list(MONTH_LABEL_TO_NUM) + [BTN_BACK, OLD_BTN_C_PAY])
NOT_MENU = ~F.text.in_(MENU_TEXTS)
MAX_MONEY = 1_000_000_000_000  # 1 trillion so'mdan katta summa — aniq xato


class LoginState(StatesGroup):
    login = State()
    password = State()


class Form(StatesGroup):  # Nazoratchi
    text = State()
    price_buy = State()
    price_sell = State()
    qty = State()
    money = State()


class FilialForm(StatesGroup):
    qty = State()
    order_qty = State()


class OrderForm(StatesGroup):
    reason = State()


class FixForm(StatesGroup):
    f_val = State()  # filial: to'g'ri qiymat
    c_val = State()  # nazoratchi: boshqa qiymat
    c_reason = State()


class AdminForm(StatesGroup):
    qty = State()
    amount = State()
    reason = State()
    fname = State()  # v13: yangi filial nomi
    flogin = State()
    fpwd = State()


class BossForm(StatesGroup):
    login = State()
    password = State()
    fname = State()  # filial nomi (qo'shish / o'zgartirish)
    c_name = State()  # nazoratchi ismi
    c_login = State()
    c_pwd = State()
    fix_amount = State()  # to'lovni tuzatish
    fix_reason = State()
    fphone = State()


class UserError(Exception):
    """Foydalanuvchiga ko'rsatiladigan xato (tranzaksiya bekor qilinadi)."""

    def __init__(self, text, retry=False):
        super().__init__(text)
        self.text, self.retry = text, retry


# =====================================================================
# Vaqt
# =====================================================================
def now_dt() -> datetime:
    return datetime.now(TZ)


def now() -> str:
    return now_dt().strftime("%Y-%m-%d %H:%M:%S")


def today_prefix() -> str:
    return now_dt().strftime("%Y-%m-%d")


def month_prefix() -> str:
    return now_dt().strftime("%Y-%m")


# =====================================================================
# Ma'lumotlar bazasi
# =====================================================================
def _sql(q: str) -> str:
    # PostgreSQL (psycopg2): ? -> %s, matndagi oddiy % belgisi -> %% (aks holda «tuple index out of range»)
    return q.replace("%", "%%").replace("?", "%s") if USE_POSTGRES else q


_PG_POOL = None


def _pg_pool():
    """PostgreSQL ulanishlar havzasi: har bir amal uchun yangi ulanish ochilmaydi (Railway'da tezroq)."""
    global _PG_POOL
    if _PG_POOL is None:
        if psycopg2 is None:
            raise RuntimeError("PostgreSQL uchun psycopg2-binary o'rnatilmagan (pip install -r requirements.txt)")
        from psycopg2.pool import SimpleConnectionPool
        _PG_POOL = SimpleConnectionPool(1, int(os.getenv("DB_POOL_MAX", "5")), DATABASE_URL, connect_timeout=15,
                                        keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3)
    return _PG_POOL


def _pg_get():
    """Havzadan tirik ulanish oladi (uzilib qolganlarini tashlab yuboradi)."""
    pool = _pg_pool()
    for _ in range(3):
        con = pool.getconn()
        try:
            if not con.closed:
                with con.cursor() as c:
                    c.execute("SELECT 1")
                con.rollback()
                return con
        except psycopg2.Error:
            pass
        pool.putconn(con, close=True)
    return pool.getconn()


def _connect():
    if USE_POSTGRES:
        return _pg_get()
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


class Tx:
    def __init__(self, cur):
        self.cur = cur

    def run(self, q, args=()):
        self.cur.execute(_sql(q), args)
        return self.cur

    def all(self, q, args=()):
        return self.run(q, args).fetchall()

    def one(self, q, args=()):
        return self.run(q, args).fetchone()

    def val(self, q, args=()):
        r = self.one(q, args)
        return r["v"] if r else None

    def insert(self, q, args=()) -> int:
        """INSERT qiladi va yangi yozuv id sini qaytaradi."""
        if USE_POSTGRES:
            return self.run(q + " RETURNING id", args).fetchone()["id"]
        return self.run(q, args).lastrowid


@contextmanager
def tx():
    """Bitta tranzaksiya: ichidagi so'rovlar yoki hammasi saqlanadi, yoki birortasi ham saqlanmaydi."""
    con = _connect()
    broken = False
    try:
        cur = con.cursor(cursor_factory=RealDictCursor) if USE_POSTGRES else con.cursor()
        yield Tx(cur)
        con.commit()
    except Exception as e:
        broken = bool(USE_POSTGRES and isinstance(e, (psycopg2.OperationalError, psycopg2.InterfaceError)))
        try:
            con.rollback()
        except Exception:
            broken = True
        raise
    finally:
        if USE_POSTGRES:
            _pg_pool().putconn(con, close=broken or bool(con.closed))
        else:
            con.close()


def rows(q, args=()):
    with tx() as t:
        return t.all(q, args)


def one(q, args=()):
    with tx() as t:
        return t.one(q, args)


def val(q, args=()):
    with tx() as t:
        return t.val(q, args)


def execute(q, args=()):
    with tx() as t:
        t.run(q, args)


INTEGRITY_ERRORS = (sqlite3.IntegrityError,) + ((psycopg2.IntegrityError,) if psycopg2 else ())


def _schema():
    pk = "SERIAL PRIMARY KEY" if USE_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    real = "DOUBLE PRECISION" if USE_POSTGRES else "REAL"
    who = "user_id BIGINT, user_name TEXT"
    return [
        f"CREATE TABLE IF NOT EXISTS books(id {pk}, name TEXT UNIQUE NOT NULL)",
        f"CREATE TABLE IF NOT EXISTS levels(id {pk}, book_id INTEGER NOT NULL, name TEXT NOT NULL, "
        f"buy_price {real} DEFAULT 0, sell_price {real} DEFAULT 0, UNIQUE(book_id,name))",
        "CREATE TABLE IF NOT EXISTS book_stock(level_id INTEGER PRIMARY KEY, qty INTEGER DEFAULT 0)",
        # Nazoratchi filialga bergan / filialdan qaytarib olgan kitoblar (qaytarishda qty va total manfiy)
        f"CREATE TABLE IF NOT EXISTS book_gives(id {pk}, dt TEXT, filial TEXT, level_id INTEGER, book_name TEXT, "
        f"level_name TEXT, qty INTEGER, price {real}, total {real}, kind TEXT, {who})",
        "CREATE TABLE IF NOT EXISTS filial_stock(filial TEXT NOT NULL, level_id INTEGER NOT NULL, qty INTEGER DEFAULT 0, "
        "PRIMARY KEY(filial, level_id))",
        f"CREATE TABLE IF NOT EXISTS filial_sales(id {pk}, dt TEXT, filial TEXT, level_id INTEGER, book_name TEXT, "
        f"level_name TEXT, qty INTEGER, price {real}, total {real}, {who})",
        f"CREATE TABLE IF NOT EXISTS filial_payments(id {pk}, dt TEXT, filial TEXT, amount {real}, debt_after {real}, {who})",
        "CREATE TABLE IF NOT EXISTS filial_accounts(filial TEXT PRIMARY KEY, login TEXT UNIQUE NOT NULL, "
        "pwd_hash TEXT NOT NULL, salt TEXT NOT NULL, dt TEXT)",
        f"CREATE TABLE IF NOT EXISTS items(id {pk}, category TEXT, name TEXT, buy_price {real} DEFAULT 0, UNIQUE(category,name))",
        "CREATE TABLE IF NOT EXISTS item_stock(item_id INTEGER PRIMARY KEY, qty INTEGER DEFAULT 0)",
        f"CREATE TABLE IF NOT EXISTS item_gives(id {pk}, dt TEXT, category TEXT, filial TEXT, item_id INTEGER, "
        f"item_name TEXT, qty INTEGER, buy_price {real}, total_buy {real})",
        f"CREATE TABLE IF NOT EXISTS water_sales(id {pk}, dt TEXT, filial TEXT, qty INTEGER, sell_price {real}, total_sell {real})",
        "CREATE TABLE IF NOT EXISTS auth_sessions(user_id BIGINT PRIMARY KEY, role TEXT NOT NULL, dt TEXT)",
        f"CREATE TABLE IF NOT EXISTS filials(id {pk}, name TEXT UNIQUE NOT NULL, active INTEGER DEFAULT 1, dt TEXT)",
        # Filialdagi kitoblar partiyalari: har bir berish o'z narxi bilan alohida partiya
        f"CREATE TABLE IF NOT EXISTS filial_lots(id {pk}, dt TEXT, filial TEXT NOT NULL, level_id INTEGER NOT NULL, "
        f"price {real} DEFAULT 0, qty_left INTEGER DEFAULT 0)",
        # Qaysi sotuv/qaytarish qaysi partiyadan nechta olgani (bekor qilishda joyiga qaytarish uchun)
        f"CREATE TABLE IF NOT EXISTS lot_moves(id {pk}, kind TEXT, ref_id INTEGER, lot_id INTEGER, qty INTEGER)",
        f"CREATE TABLE IF NOT EXISTS controller_accounts(id {pk}, login TEXT UNIQUE NOT NULL, name TEXT, "
        "pwd_hash TEXT NOT NULL, salt TEXT NOT NULL, dt TEXT)",
        f"CREATE TABLE IF NOT EXISTS payment_fixes(id {pk}, dt TEXT, payment_id INTEGER, filial TEXT, pay_dt TEXT, "
        f"old_amount {real}, new_amount {real}, reason TEXT, {who})",
        "CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)",
        f"CREATE TABLE IF NOT EXISTS price_history(id {pk}, dt TEXT, level_id INTEGER, book_name TEXT, level_name TEXT, "
        f"old_buy {real}, old_sell {real}, new_buy {real}, new_sell {real}, {who})",
        f"CREATE TABLE IF NOT EXISTS sms_log(id {pk}, dt TEXT, filial TEXT, phone TEXT, text TEXT, status TEXT, error TEXT, "
        "ref TEXT)",
        f"CREATE TABLE IF NOT EXISTS report_log(id {pk}, dt TEXT, kind TEXT, chat_id BIGINT, status TEXT, error TEXT)",
        # Filial so'ragan sotuv tuzatishlari (v10)
        f"CREATE TABLE IF NOT EXISTS sale_fixes(id {pk}, dt TEXT, filial TEXT, sale_id INTEGER, sale_text TEXT, field TEXT, "
        f"old_val TEXT, new_val TEXT, final_val TEXT, status TEXT, note TEXT, new_sale_id INTEGER, done_dt TEXT, done_by TEXT, {who})",
        # Parollarni kim ko'rgani / yangilagani (v10)
        f"CREATE TABLE IF NOT EXISTS secret_log(id {pk}, dt TEXT, user_id BIGINT, user_name TEXT, role TEXT, filial TEXT, action TEXT)",
        # Filial zakaslari (v9)
        f"CREATE TABLE IF NOT EXISTS orders(id {pk}, dt TEXT, filial TEXT, level_id INTEGER, book_name TEXT, level_name TEXT, "
        f"qty INTEGER, deliver_date TEXT, status TEXT, given_qty INTEGER, note TEXT, done_dt TEXT, done_by TEXT, {who})",
        # Markaziy omborga kirim (v8): admin bekor qila olishi uchun har bir kirim yozib boriladi
        f"CREATE TABLE IF NOT EXISTS stock_ins(id {pk}, dt TEXT, level_id INTEGER, book_name TEXT, level_name TEXT, "
        f"qty INTEGER, cancelled INTEGER DEFAULT 0, ref_id INTEGER, note TEXT, {who})",
    ]


NEW_COLUMNS = [
    ("item_gives", "item_name", "TEXT"),
    ("item_gives", "user_id", "BIGINT"), ("item_gives", "user_name", "TEXT"),
    ("water_sales", "user_id", "BIGINT"), ("water_sales", "user_name", "TEXT"),
    ("auth_sessions", "filial", "TEXT"),
    ("filial_payments", "kind", "TEXT"),  # 'debt' — qarz to'lovi (debt_after = to'lovdan keyin qolgan qarz)
    ("auth_sessions", "login", "TEXT"), ("auth_sessions", "cred", "TEXT"),
    ("book_gives", "lot_id", "INTEGER"),
    # v7: tarix o'chirilmaydi — bekor qilish/tuzatish teskari yozuv bilan (ref_id = asl yozuv, cancelled = 1 asl yozuvda)
    ("book_gives", "cancelled", "INTEGER DEFAULT 0"), ("book_gives", "ref_id", "INTEGER"),
    ("filial_sales", "kind", "TEXT"), ("filial_sales", "cancelled", "INTEGER DEFAULT 0"), ("filial_sales", "ref_id", "INTEGER"),
    ("filial_payments", "cancelled", "INTEGER DEFAULT 0"), ("filial_payments", "ref_id", "INTEGER"),
    ("filial_payments", "note", "TEXT"),
    ("item_gives", "cancelled", "INTEGER DEFAULT 0"), ("item_gives", "ref_id", "INTEGER"),
    ("water_sales", "cancelled", "INTEGER DEFAULT 0"), ("water_sales", "ref_id", "INTEGER"),
    ("filials", "phone", "TEXT"),
    ("book_gives", "note", "TEXT"), ("filial_sales", "note", "TEXT"),
    ("books", "archived", "INTEGER DEFAULT 0"), ("levels", "archived", "INTEGER DEFAULT 0"),
    ("filial_accounts", "pwd_enc", "TEXT"),  # v10: shifrlangan parol (nazoratchi ko'ra olishi uchun)
]


def init_db():
    with tx() as t:
        for q in _schema():
            t.run(q)
        for table, col, typ in NEW_COLUMNS:
            if USE_POSTGRES:
                t.run(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ}")
            else:
                cols = {r["name"] for r in t.all(f"PRAGMA table_info({table})")}
                if col not in cols:
                    t.run(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        old = t.all("SELECT DISTINCT filial FROM filial_payments WHERE kind IS NULL")
        for r in old:  # v4 dan qolgan to'lovlar: debt_after endi «to'lovdan keyin qolgan qarz»
            recompute_debt_after(t, r["filial"])
        if not t.val("SELECT COUNT(*) AS v FROM filials"):
            for name in DEFAULT_FILIALS:
                t.run("INSERT INTO filials(name, active, dt) VALUES(?,1,?)", (name, now()))
        if not t.val("SELECT v FROM meta WHERE k='lots_v6'"):
            migrate_lots(t)
            t.run("INSERT INTO meta(k, v) VALUES('lots_v6', ?)", (now(),))
        if SEED_CATALOG and not t.val("SELECT v FROM meta WHERE k='catalog_v10'"):
            seed_catalog(t)
            t.run("INSERT INTO meta(k, v) VALUES('catalog_v10', ?)", (now(),))
    reload_filials()


def seed_catalog(t: "Tx"):
    """BOOK_CATALOG dagi fan va darajalarni qo'shadi (katta-kichik harf farqi hisobga olinmaydi, borlari takrorlanmaydi)."""
    for book, levels in BOOK_CATALOG:
        bid = t.val("SELECT id AS v FROM books WHERE UPPER(TRIM(name))=?", (book.upper(),))
        if not bid:
            bid = t.insert("INSERT INTO books(name) VALUES(?)", (book,))
        for lv in levels:
            if not t.val("SELECT id AS v FROM levels WHERE book_id=? AND UPPER(TRIM(name))=?", (bid, lv.upper())):
                t.insert("INSERT INTO levels(book_id, name) VALUES(?,?)", (bid, lv))


def recompute_debt_after(t: "Tx", filial):
    """Filialning har bir to'lovi uchun «to'lovdan keyin qolgan qarz»ni tarixdan qayta hisoblaydi."""
    for p in t.all("SELECT id, dt FROM filial_payments WHERE filial=? ORDER BY dt, id", (filial,)):
        given = _num(t.val("SELECT COALESCE(SUM(total),0) AS v FROM book_gives WHERE filial=? AND dt<=?", (filial, p["dt"])))
        paid = _num(t.val("SELECT COALESCE(SUM(amount),0) AS v FROM filial_payments WHERE filial=? AND (dt<? OR (dt=? AND id<=?))",
                          (filial, p["dt"], p["dt"], p["id"])))
        t.run("UPDATE filial_payments SET debt_after=?, kind='debt' WHERE id=?", (round(given - paid, 2), p["id"]))


def migrate_lots(t: "Tx"):
    """v5 gacha filialdagi kitoblar partiyasiz saqlangan. Hozirgi qoldiqni oxirgi berilgan narxda bitta partiya qilamiz."""
    n = 0
    for r in t.all("SELECT filial, level_id, qty FROM filial_stock WHERE qty>0"):
        p = t.val("SELECT price AS v FROM book_gives WHERE filial=? AND level_id=? AND kind='give' ORDER BY id DESC LIMIT 1",
                  (r["filial"], r["level_id"]))
        if p is None:
            p = t.val("SELECT sell_price AS v FROM levels WHERE id=?", (r["level_id"],))
        t.run("INSERT INTO filial_lots(dt, filial, level_id, price, qty_left) VALUES(?,?,?,?,?)",
              (now(), r["filial"], r["level_id"], _num(p), int(r["qty"])))
        n += 1
    if n:
        log.info("Filial qoldiqlari %s ta partiyaga o'tkazildi.", n)


def reload_filials():
    """Faol filiallar ro'yxatini bazadan yangilaydi (FILIALS ro'yxati joyida o'zgaradi)."""
    data = rows("SELECT id, name FROM filials WHERE active=1 ORDER BY id")
    FILIALS[:] = [r["name"] for r in data]
    FILIAL_IDS.clear()
    FILIAL_IDS.update({r["name"]: r["id"] for r in data})


def filial_by_id(fid) -> Optional[str]:
    try:
        r = one("SELECT name FROM filials WHERE id=? AND active=1", (int(fid),))
    except (TypeError, ValueError):
        return None
    return r["name"] if r else None


# ---------- Hisob-kitob funksiyalari ----------
def _num(v):
    return float(v or 0)


def central_qty(t: Tx, level_id) -> int:
    return int(t.val("SELECT qty AS v FROM book_stock WHERE level_id=?", (level_id,)) or 0)


def filial_qty(t: Tx, filial, level_id) -> int:
    return int(t.val("SELECT qty AS v FROM filial_stock WHERE filial=? AND level_id=?", (filial, level_id)) or 0)


def filial_debt(t: Tx, filial) -> float:
    """Filial qarzi = filialga berilgan kitoblar summasi (qaytarilganlari ayrilgan) - nazoratchiga to'langan qarz.
    Filial o'quvchiga kitob sotganda qarz KAMAYMAYDI — qarz faqat «💳 Qarzni to'lash» orqali kamayadi."""
    given = _num(t.val("SELECT COALESCE(SUM(total),0) AS v FROM book_gives WHERE filial=?", (filial,)))
    paid = _num(t.val("SELECT COALESCE(SUM(amount),0) AS v FROM filial_payments WHERE filial=?", (filial,)))
    return round(given - paid, 2)


def filial_price(t: Tx, filial, level_id) -> float:
    """Filialdagi navbatdagi (eng eski partiya) kitob narxi. Partiya bo'lmasa — oxirgi berilgan narx."""
    p = t.val("SELECT price AS v FROM filial_lots WHERE filial=? AND level_id=? AND qty_left>0 ORDER BY id LIMIT 1",
              (filial, level_id))
    if p is None:
        p = t.val("SELECT price AS v FROM book_gives WHERE filial=? AND level_id=? AND kind='give' ORDER BY id DESC LIMIT 1",
                  (filial, level_id))
    if p is None:
        p = t.val("SELECT sell_price AS v FROM levels WHERE id=?", (level_id,))
    return _num(p)


def lot_add(t: Tx, filial, level_id, qty, price) -> int:
    return t.insert("INSERT INTO filial_lots(dt, filial, level_id, price, qty_left) VALUES(?,?,?,?,?)",
                    (now(), filial, level_id, price, qty))


def lots_take(t: Tx, kind, ref_id, filial, level_id, qty) -> float:
    """Filial partiyalaridan (eng eskisidan boshlab) qty ta kitob oladi va ularning haqiqiy summasini qaytaradi."""
    need, total = qty, 0.0
    for lot in t.all("SELECT id, price, qty_left FROM filial_lots WHERE filial=? AND level_id=? AND qty_left>0 ORDER BY id",
                     (filial, level_id)):
        take = min(need, int(lot["qty_left"]))
        t.run("UPDATE filial_lots SET qty_left=qty_left-? WHERE id=?", (take, lot["id"]))
        t.run("INSERT INTO lot_moves(kind, ref_id, lot_id, qty) VALUES(?,?,?,?)", (kind, ref_id, lot["id"], take))
        total += take * _num(lot["price"])
        need -= take
        if need <= 0:
            break
    if need > 0:  # eski ma'lumotlarda partiya yetmasa — oxirgi narxda
        p = t.val("SELECT price AS v FROM book_gives WHERE filial=? AND level_id=? AND kind='give' ORDER BY id DESC LIMIT 1",
                  (filial, level_id))
        total += need * _num(p)
    return round(total, 2)


def lots_restore(t: Tx, kind, ref_id, filial, level_id, qty, price):
    """lots_take ni bekor qiladi: kitoblarni o'zi olingan partiyalarga qaytaradi."""
    moves = t.all("SELECT lot_id, qty FROM lot_moves WHERE kind=? AND ref_id=?", (kind, ref_id))
    back = 0
    for mv in moves:
        t.run("UPDATE filial_lots SET qty_left=qty_left+? WHERE id=?", (int(mv["qty"]), mv["lot_id"]))
        back += int(mv["qty"])
    t.run("DELETE FROM lot_moves WHERE kind=? AND ref_id=?", (kind, ref_id))
    if qty - back > 0:
        lot_add(t, filial, level_id, qty - back, price)


REVERSIBLE = {"book_gives": ("qty", "total"), "filial_sales": ("qty", "total"), "filial_payments": ("amount",),
              "stock_ins": ("qty",)}


def insert_reversal(t: Tx, table: str, r, uid, uname, kind="cancel", **override) -> int:
    """Asl yozuvni o'chirmasdan teskari yozuv qo'shadi (miqdor va summa manfiy), asl yozuvni «bekor qilingan» deb belgilaydi."""
    data = {k: r[k] for k in r.keys() if k not in ("id",)}
    for col in REVERSIBLE[table]:
        data[col] = -(data.get(col) or 0)
    data.update(dt=now(), ref_id=r["id"], cancelled=0, user_id=uid, user_name=uname)
    if table in ("book_gives", "filial_sales", "filial_payments"):
        data["kind"] = kind
    full = override.pop("full", True)
    data.update(override)
    cols = list(data)
    new_id = t.insert(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})", tuple(data[c] for c in cols))
    if full:
        t.run(f"UPDATE {table} SET cancelled=1 WHERE id=?", (r["id"],))
    return new_id


def lots_restore_partial(t: Tx, kind, ref_id, filial, level_id, qty, price) -> float:
    """lots_take ning bir qismini bekor qiladi: qty ta kitobni oxirgi olingan partiyalardan boshlab qaytaradi.
    Qaytarilgan kitoblarning partiya narxidagi summasini qaytaradi."""
    need, total = qty, 0.0
    for mv in t.all("SELECT m.id, m.lot_id, m.qty, l.price FROM lot_moves m JOIN filial_lots l ON l.id=m.lot_id "
                    "WHERE m.kind=? AND m.ref_id=? AND m.qty>0 ORDER BY m.id DESC", (kind, ref_id)):
        back = min(need, int(mv["qty"]))
        t.run("UPDATE filial_lots SET qty_left=qty_left+? WHERE id=?", (back, mv["lot_id"]))
        t.run("UPDATE lot_moves SET qty=qty-? WHERE id=?", (back, mv["id"]))
        total += back * _num(mv["price"])
        need -= back
        if need <= 0:
            break
    if need > 0:  # eski ma'lumotlar: partiya topilmasa yangi partiya ochiladi
        lot_add(t, filial, level_id, need, price)
        total += need * price
    return round(total, 2)


def lots_text(t: Tx, filial, level_id) -> str:
    """'5 ta × 50.000 so'm, 3 ta × 60.000 so'm'"""
    data = t.all("SELECT price, SUM(qty_left) AS q FROM filial_lots WHERE filial=? AND level_id=? AND qty_left>0 "
                 "GROUP BY price ORDER BY MIN(id)", (filial, level_id))
    return ", ".join(f"{int(r['q'])} ta × {fmt_money(r['price'])}" for r in data)


def filial_stock_value(t: Tx, filial, level_id) -> float:
    v = t.val("SELECT COALESCE(SUM(qty_left*price),0) AS v FROM filial_lots WHERE filial=? AND level_id=?", (filial, level_id))
    return _num(v)


def level_info(t: Tx, level_id):
    return t.one("SELECT l.*, b.name AS book_name FROM levels l JOIN books b ON b.id=l.book_id WHERE l.id=?", (level_id,))


def add_central(t: Tx, level_id, qty):
    t.run("INSERT INTO book_stock(level_id,qty) VALUES(?,?) "
          "ON CONFLICT(level_id) DO UPDATE SET qty=book_stock.qty+excluded.qty", (level_id, qty))


def log_stock_in(t: Tx, level_id, qty, uid, uname):
    lev = level_info(t, level_id)
    t.run("INSERT INTO stock_ins(dt,level_id,book_name,level_name,qty,user_id,user_name) VALUES(?,?,?,?,?,?,?)",
          (now(), level_id, lev["book_name"] if lev else "", lev["name"] if lev else "", qty, uid, uname))


def add_filial(t: Tx, filial, level_id, qty):
    t.run("INSERT INTO filial_stock(filial,level_id,qty) VALUES(?,?,?) "
          "ON CONFLICT(filial,level_id) DO UPDATE SET qty=filial_stock.qty+excluded.qty", (filial, level_id, qty))


def take_central(t: Tx, level_id, qty):
    if t.run("UPDATE book_stock SET qty=qty-? WHERE level_id=? AND qty>=?", (qty, level_id, qty)).rowcount != 1:
        raise UserError(f"❌ Omborda yetarli emas. Qolgan: {central_qty(t, level_id)} ta. Boshqa son yozing.", retry=True)


def take_filial(t: Tx, filial, level_id, qty):
    if t.run("UPDATE filial_stock SET qty=qty-? WHERE filial=? AND level_id=? AND qty>=?",
             (qty, filial, level_id, qty)).rowcount != 1:
        raise UserError(f"❌ Filialda yetarli emas. Qolgan: {filial_qty(t, filial, level_id)} ta. Boshqa son yozing.",
                        retry=True)


# =====================================================================
# Avtorizatsiya
# =====================================================================
SESSION_CACHE: Dict[int, Optional[Tuple[str, Optional[str], Optional[str]]]] = {}  # uid -> (rol, filial, login)
FAILED_LOGINS: Dict[int, list] = {}  # user_id -> [urinishlar, bloklangan_vaqt]
OWNER_LOGIN = "@owner"


def hash_password(pwd: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pwd.encode(), bytes.fromhex(salt), 200_000).hex()


def _skeys():
    base = hashlib.sha256(("nazoratchibot:" + (SECRET_KEY or BOT_TOKEN)).encode()).digest()
    return hmac.new(base, b"enc", "sha256").digest(), hmac.new(base, b"mac", "sha256").digest()


def _stream(key: bytes, nonce: bytes, n: int) -> bytes:
    out, i = b"", 0
    while len(out) < n:
        out += hmac.new(key, nonce + i.to_bytes(4, "big"), "sha256").digest()
        i += 1
    return out[:n]


def seal(text: str) -> str:
    """Parolni shifrlaydi (kalit — SECRET_KEY). Bazadan yoki zaxira fayldan kalitsiz o'qib bo'lmaydi."""
    kenc, kmac = _skeys()
    nonce, data = secrets.token_bytes(16), text.encode()
    ct = bytes(a ^ b for a, b in zip(data, _stream(kenc, nonce, len(data))))
    tag = hmac.new(kmac, nonce + ct, "sha256").digest()[:16]
    return base64.urlsafe_b64encode(nonce + ct + tag).decode()


def unseal(token) -> Optional[str]:
    try:
        raw = base64.urlsafe_b64decode(str(token or "").encode())
        nonce, ct, tag = raw[:16], raw[16:-16], raw[-16:]
        kenc, kmac = _skeys()
        if len(raw) < 33 or not hmac.compare_digest(tag, hmac.new(kmac, nonce + ct, "sha256").digest()[:16]):
            return None
        return bytes(a ^ b for a, b in zip(ct, _stream(kenc, nonce, len(ct)))).decode()
    except Exception:
        return None


def _fp(*parts) -> str:
    return hashlib.sha256(":".join(parts).encode()).hexdigest()[:16]


def current_cred(role, login, filial, uid) -> Optional[str]:
    """Login/parolning hozirgi «izi». Parol o'zgarsa yoki hisob o'chirilsa iz o'zgaradi va eski sessiya bekor bo'ladi."""
    if role == ROLE_FILIAL:
        acc = one("SELECT login, salt FROM filial_accounts WHERE filial=?", (filial,))
        return acc["salt"] if acc and acc["login"] == login and filial in FILIALS else None
    if role == ROLE_CTRL:
        if CONTROLLER_LOGIN and CONTROLLER_PASSWORD and login == CONTROLLER_LOGIN:
            return _fp(CONTROLLER_LOGIN, CONTROLLER_PASSWORD)
        acc = one("SELECT salt FROM controller_accounts WHERE login=?", (login,))
        return acc["salt"] if acc else None
    if role == ROLE_ADMIN:
        return _fp("admin", ADMIN_LOGIN, ADMIN_PASSWORD) if ADMIN_LOGIN and ADMIN_PASSWORD and login == ADMIN_LOGIN else None
    if role == ROLE_BOSS:
        if login == OWNER_LOGIN:
            return None  # v10: parolsiz kirish yo'q
        if BOSS_LOGIN and BOSS_PASSWORD and login == BOSS_LOGIN:
            return _fp(BOSS_LOGIN, BOSS_PASSWORD)
    return None


SESSION_SEEN: Dict[int, float] = {}  # uid -> oxirgi harakat vaqti (epoch)
SESSION_DB_TOUCH: Dict[int, float] = {}


def _epoch(dt) -> float:
    try:
        return datetime.strptime(str(dt)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ).timestamp()
    except (TypeError, ValueError):
        return time.time()


def session_expired(uid: int, role: str) -> bool:
    limit = ADMIN_IDLE_MINUTES * 60 if role == ROLE_ADMIN else SESSION_IDLE_HOURS * 3600
    if role == ROLE_FILIAL or limit <= 0:
        return False
    if uid not in SESSION_SEEN:
        SESSION_SEEN[uid] = _epoch(val("SELECT dt AS v FROM auth_sessions WHERE user_id=?", (uid,)))
    return time.time() - SESSION_SEEN[uid] > limit


def touch_session(uid: int):
    t = time.time()
    SESSION_SEEN[uid] = t
    if t - SESSION_DB_TOUCH.get(uid, 0) > 60:
        SESSION_DB_TOUCH[uid] = t
        execute("UPDATE auth_sessions SET dt=? WHERE user_id=?", (now(), uid))


def get_session(uid: int):
    if uid not in SESSION_CACHE:
        r = one("SELECT role, filial, login, cred FROM auth_sessions WHERE user_id=?", (uid,))
        ok = (r and r["role"] in ROLE_NAMES and r["cred"]
              and current_cred(r["role"], r["login"], r["filial"], uid) == r["cred"])
        SESSION_CACHE[uid] = (r["role"], r["filial"], r["login"]) if ok else None
    return SESSION_CACHE[uid]


def set_session(uid: int, role: Optional[str], filial: Optional[str] = None, login: Optional[str] = None):
    if role:
        cred = current_cred(role, login, filial, uid)
        execute("INSERT INTO auth_sessions(user_id, role, filial, login, cred, dt) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET role=excluded.role, filial=excluded.filial, login=excluded.login, "
                "cred=excluded.cred, dt=excluded.dt", (uid, role, filial, login, cred, now()))
        SESSION_CACHE[uid] = (role, filial, login)
        SESSION_SEEN[uid] = SESSION_DB_TOUCH[uid] = time.time()
    else:
        execute("DELETE FROM auth_sessions WHERE user_id=?", (uid,))
        SESSION_CACHE[uid] = None


def logout_filial(filial: str):
    execute("DELETE FROM auth_sessions WHERE role=? AND filial=?", (ROLE_FILIAL, filial))
    SESSION_CACHE.clear()


def _eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def check_login(role: str, login: str, pwd: str) -> Tuple[bool, Optional[str], Optional[str]]:
    """(muvaffaqiyat, filial, login)"""
    if role == ROLE_FILIAL:
        acc = one("SELECT * FROM filial_accounts WHERE login=?", (login,))
        if acc and acc["filial"] in FILIALS and _eq(hash_password(pwd, acc["salt"]), acc["pwd_hash"]):
            return True, acc["filial"], acc["login"]
        return False, None, None
    good = {ROLE_CTRL: (CONTROLLER_LOGIN, CONTROLLER_PASSWORD), ROLE_BOSS: (BOSS_LOGIN, BOSS_PASSWORD),
            ROLE_ADMIN: (ADMIN_LOGIN, ADMIN_PASSWORD)}[role]
    if all(good) and _eq(login, good[0]) and _eq(pwd, good[1]):
        return True, None, login
    if role == ROLE_CTRL:  # Rahbar qo'shgan nazoratchilar
        acc = one("SELECT * FROM controller_accounts WHERE login=?", (login,))
        if acc and _eq(hash_password(pwd, acc["salt"]), acc["pwd_hash"]):
            return True, None, acc["login"]
    return False, None, None


def role_configured(role: str) -> bool:
    if role == ROLE_FILIAL:
        return bool(val("SELECT COUNT(*) AS v FROM filial_accounts"))
    if role == ROLE_CTRL:
        return bool(CONTROLLER_LOGIN and CONTROLLER_PASSWORD) or bool(val("SELECT COUNT(*) AS v FROM controller_accounts"))
    if role == ROLE_ADMIN:
        return bool(ADMIN_LOGIN and ADMIN_PASSWORD)
    return bool(BOSS_LOGIN and BOSS_PASSWORD)


def login_blocked_for(uid: int) -> int:
    rec = FAILED_LOGINS.get(uid)
    return int(rec[1] - time.time()) if rec and rec[1] > time.time() else 0


def register_failed_login(uid: int):
    rec = FAILED_LOGINS.setdefault(uid, [0, 0])
    if rec[1] and rec[1] <= time.time():
        rec[0], rec[1] = 0, 0
    rec[0] += 1
    if rec[0] >= MAX_LOGIN_ATTEMPTS:
        rec[1] = time.time() + LOGIN_BLOCK_SECONDS


class SessionMiddleware(BaseMiddleware):
    """Har bir xabar va tugma uchun foydalanuvchi rolini (va filialini) aniqlaydi."""

    async def __call__(self, handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
                       event: TelegramObject, data: Dict[str, Any]) -> Any:
        if isinstance(event, CallbackQuery):
            try:
                await event.answer()
            except Exception:
                pass
        s = get_session(event.from_user.id) if event.from_user else None
        if s and session_expired(event.from_user.id, s[0]):
            set_session(event.from_user.id, None)
            st = data.get("state")
            if st:
                await st.clear()
            msg = event if isinstance(event, Message) else getattr(event, "message", None)
            if msg:
                await msg.answer("⏳ Uzoq vaqt harakat bo'lmagani uchun xavfsizlik maqsadida tizimdan chiqarildingiz.\n"
                                 "Qaytadan login va parol bilan kiring.", reply_markup=main_kb())
            return None
        if s:
            touch_session(event.from_user.id)
        data["role"], data["filial"] = (s[0], s[1]) if s else (None, None)
        return await handler(event, data)


class IsFilial(Filter):
    """Xabar matni faol filial nomi (filiallar ro'yxati bot ishlayotganda o'zgarishi mumkin)."""

    async def __call__(self, event: TelegramObject) -> bool:
        return isinstance(event, Message) and event.text in FILIALS


class RoleFilter(Filter):
    def __init__(self, role: str):
        self.role = role

    async def __call__(self, event: TelegramObject, role: Optional[str] = None) -> bool:
        return role == self.role


public_r = Router(name="public")
filial_r = Router(name="filial")
ctrl_r = Router(name="controller")
boss_r = Router(name="boss")
admin_r = Router(name="admin")
fallback_r = Router(name="fallback")
for _r, _role in ((filial_r, ROLE_FILIAL), (ctrl_r, ROLE_CTRL), (boss_r, ROLE_BOSS), (admin_r, ROLE_ADMIN)):
    _r.message.filter(RoleFilter(_role))
    _r.callback_query.filter(RoleFilter(_role))


def setup_dispatcher(dp: Dispatcher):
    dp.message.outer_middleware(SessionMiddleware())
    dp.callback_query.outer_middleware(SessionMiddleware())
    dp.include_routers(public_r, filial_r, ctrl_r, boss_r, admin_r, fallback_r)


# =====================================================================
# Yordamchi funksiyalar
# =====================================================================
def fmt_money(value):
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        value = 0
    return f"{value:,.0f}".replace(",", ".") + " so'm"


def debt_label(value) -> str:
    value = float(value or 0)
    if value < 0:
        return f"oldindan to'langan {fmt_money(-value)}"
    return fmt_money(value)


def fmt_dt(dt: str) -> str:
    """'2026-11-24 13:05:10' -> '24.11.2026 13:05'"""
    dt = str(dt or "")
    return f"{dt[8:10]}.{dt[5:7]}.{dt[:4]} {dt[11:16]}" if len(dt) >= 16 else dt


def filial_title(f: str) -> str:
    return f.split("-", 1)[1] if "-" in f else f


def parse_money(text):
    raw = (text or "").lower().replace("so'm", "").replace("sum", "").replace("сум", "")
    raw = raw.replace(" ", "").replace("\u00a0", "").replace(".", "").replace(",", "").replace("'", "")
    if not raw.isdigit() or len(raw) > 13:
        raise ValueError("summa noto'g'ri")
    return float(raw)


def parse_qty(text) -> Optional[int]:
    try:
        q = int((text or "").strip())
    except ValueError:
        return None
    return q if q > 0 else None


def user_name(m) -> str:
    """Kim kiritgani: Telegram ismi + login (nazoratchilar alohida loginda bo'lsa, kim ekani aniq ko'rinadi)."""
    u = m.from_user
    name = u.full_name or u.username or str(u.id)
    s = SESSION_CACHE.get(u.id)
    if s and s[2] and s[2] != OWNER_LOGIN:
        name = f"{name} [{s[2]}]"
    return name[:100]


async def fresh(state: FSMContext, **kw):
    """Holatni tozalaydi va yangi ma'lumot yozadi."""
    await state.clear()
    if kw:
        await state.set_data(dict(kw))


async def send_long(m: Message, text: str, reply_markup=None):
    """Telegram 4096 belgi limitidan oshmaslik uchun matnni bo'lib yuboradi."""
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > TG_LIMIT and cur:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    chunks.append(cur)
    for i, ch in enumerate(chunks):
        await m.answer(ch, reply_markup=reply_markup if i == len(chunks) - 1 else None)


async def safe_edit(c: CallbackQuery, text: str, reply_markup=None):
    try:
        await c.message.edit_text(text, reply_markup=reply_markup)
    except Exception:
        await c.message.answer(text, reply_markup=reply_markup)


def sms_money(v) -> str:
    return f"{float(v or 0):,.0f}".replace(",", " ")


def normalize_phone(raw: str) -> Optional[str]:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if len(digits) == 9:
        digits = "998" + digits
    return digits if len(digits) == 12 and digits.startswith("998") else None


_ESKIZ = {"token": None}


async def _eskiz_token(session, force=False):
    if _ESKIZ["token"] and not force:
        return _ESKIZ["token"]
    async with session.post(f"{ESKIZ_URL}/auth/login", data={"email": ESKIZ_EMAIL, "password": ESKIZ_PASSWORD}) as r:
        js = await r.json(content_type=None)
        if r.status != 200 or not (js.get("data") or {}).get("token"):
            raise RuntimeError(f"Eskiz login xato: HTTP {r.status} {str(js)[:200]}")
        _ESKIZ["token"] = js["data"]["token"]
        return _ESKIZ["token"]


async def sms_provider_send(phone: str, text: str):
    """Haqiqiy SMS yuborish. Xato bo'lsa exception ko'taradi."""
    if SMS_PROVIDER != "eskiz":
        raise RuntimeError(f"Noma'lum SMS_PROVIDER: {SMS_PROVIDER}")
    import aiohttp
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        for attempt in (1, 2):  # token eskirgan bo'lsa bir marta yangilab qayta urinadi
            token = await _eskiz_token(session, force=attempt == 2)
            async with session.post(f"{ESKIZ_URL}/message/sms/send", headers={"Authorization": f"Bearer {token}"},
                                    data={"mobile_phone": phone, "message": text, "from": SMS_FROM}) as r:
                body = await r.text()
                if r.status == 401 and attempt == 1:
                    continue
                if r.status >= 300:
                    raise RuntimeError(f"HTTP {r.status}: {body[:200]}")
                return body[:200]


async def send_payment_sms(filial: str, amount, debt_after, when: str, ref: str) -> str:
    """To'lovdan keyin SMS. Natija sms_log ga yoziladi. Xato to'lovni bekor qilmaydi. Holatni qaytaradi."""
    r = one("SELECT phone FROM filials WHERE name=?", (filial,))
    phone = normalize_phone(r["phone"] if r else "")
    text = SMS_TEMPLATE.format(sana=when, summa=sms_money(amount), qarz=sms_money(debt_after), filial=filial)
    if not SMS_PROVIDER:
        status, err = "o'chiq", "SMS_PROVIDER sozlanmagan"
    elif not phone:
        status, err = "raqam yo'q", "Filial telefon raqami kiritilmagan"
    else:
        sid = 0
        with tx() as t:
            sid = t.insert("INSERT INTO sms_log(dt,filial,phone,text,status,error,ref) VALUES(?,?,?,?,?,?,?)",
                           (now(), filial, phone, text, "navbatda", "", ref))
        status, err = "yuborildi", ""
        for attempt in (1, 2):
            try:
                err = await sms_provider_send(phone, text) or ""
                status = "yuborildi"
                break
            except Exception as e:
                status, err = "xato", str(e)[:300]
                log.warning("SMS xato (%s, urinish %s): %s", filial, attempt, e)
                await asyncio.sleep(2)
        execute("UPDATE sms_log SET status=?, error=?, dt=? WHERE id=?", (status, err, now(), sid))
        return status
    execute("INSERT INTO sms_log(dt,filial,phone,text,status,error,ref) VALUES(?,?,?,?,?,?,?)",
            (now(), filial, phone or "", text, status, err, ref))
    return status


async def deliver_report(bot: Bot, kind: str, text: Optional[str] = None, doc: Optional[Tuple[str, bytes]] = None,
                         extra_chats=()) -> int:
    """Telegram hisobotini rahbarlarga (va REPORT_CHAT_IDS guruhlariga) yuboradi, natijani report_log ga yozadi."""
    ids = {r["user_id"] for r in rows("SELECT user_id FROM auth_sessions WHERE role=?", (ROLE_BOSS,)) if get_session(r["user_id"])}
    ids |= set(REPORT_CHAT_IDS) | set(extra_chats)
    ok = 0
    for cid in ids:
        try:
            if text:
                for i in range(0, len(text), TG_LIMIT):
                    await bot.send_message(cid, text[i:i + TG_LIMIT])
            if doc:
                await bot.send_document(cid, BufferedInputFile(doc[1], filename=doc[0]))
            execute("INSERT INTO report_log(dt,kind,chat_id,status,error) VALUES(?,?,?,?,?)", (now(), kind, cid, "yuborildi", ""))
            ok += 1
        except Exception as e:
            log.warning("Hisobot yuborilmadi (%s): %s", cid, e)
            execute("INSERT INTO report_log(dt,kind,chat_id,status,error) VALUES(?,?,?,?,?)",
                    (now(), kind, cid, "xato", str(e)[:300]))
    return ok


async def notify_role(bot: Bot, role: str, text: str, exclude: int = 0) -> int:
    """Shu roldagi (masalan, Rahbar) hamma kirgan foydalanuvchilarga xabar yuboradi."""
    sent = 0
    for r in rows("SELECT user_id FROM auth_sessions WHERE role=?", (role,)):
        if r["user_id"] == exclude or not get_session(r["user_id"]):
            continue
        try:
            for i in range(0, len(text), TG_LIMIT):
                await bot.send_message(r["user_id"], text[i:i + TG_LIMIT])
            sent += 1
        except Exception as e:
            log.warning("Xabar yuborilmadi (%s): %s", r["user_id"], e)
    return sent


async def notify_filial(bot: Bot, filial: str, text: str) -> int:
    """Filial xodimlariga (botga kirgan bo'lsa) xabar yuboradi. Nechta xodimga yetkazilganini qaytaradi."""
    sent = 0
    for r in rows("SELECT user_id FROM auth_sessions WHERE role=? AND filial=?", (ROLE_FILIAL, filial)):
        if not get_session(r["user_id"]):
            continue
        try:
            await bot.send_message(r["user_id"], text)
            sent += 1
        except Exception as e:
            log.warning("Filialga xabar yuborilmadi (%s): %s", r["user_id"], e)
    return sent


# =====================================================================
# Klaviaturalar
# =====================================================================
def kb(buttons, cols=1):
    b = InlineKeyboardBuilder()
    for text, data in buttons:
        b.button(text=text, callback_data=data)
    b.adjust(cols)
    return b.as_markup()


def rkb(texts, cols=2):
    rows_ = [[KeyboardButton(text=t) for t in texts[i:i + cols]] for i in range(0, len(texts), cols)]
    return ReplyKeyboardMarkup(keyboard=rows_, resize_keyboard=True)


def main_kb(): return rkb([BTN_FILIALS, BTN_CTRL, BTN_BOSS], 3)
def filial_kb(): return rkb(FILIAL_MENU)
def ctrl_kb(): return rkb(CTRL_MENU)
def boss_kb(): return rkb(BOSS_MENU)
def admin_kb(): return rkb(ADMIN_MENU, 1)
def book_kb(): return rkb(BOOK_MENU)
def filials_kb(): return rkb(FILIALS + [BTN_BACK])
def report_kb(): return rkb(REPORT_MENU)
def month_kb(): return rkb(list(MONTH_LABEL_TO_NUM) + [BTN_BACK], 3)


def role_kb(role):
    return {ROLE_FILIAL: filial_kb, ROLE_CTRL: ctrl_kb, ROLE_BOSS: boss_kb, ROLE_ADMIN: admin_kb}.get(role, main_kb)()


def book_buttons():
    bs = rows("SELECT id, name FROM books WHERE COALESCE(archived,0)=0 ORDER BY name")
    if not bs:
        return None
    return kb([(b["name"], f"book:{b['id']}") for b in bs] + [("⬅️ Orqaga", "nav:books")])


def level_buttons(book_id):
    ls = rows("SELECT id, name FROM levels WHERE book_id=? AND COALESCE(archived,0)=0 ORDER BY name", (book_id,))
    if not ls:
        return None
    return kb([(lv["name"], f"level:{lv['id']}") for lv in ls] + [("⬅️ Orqaga", "nav:books")])


def central_level_buttons(prefix):
    """Markaziy omborda bor kitob darajalari (filialga berish uchun)."""
    data = rows("SELECT l.id, b.name AS book, l.name AS level, s.qty FROM book_stock s JOIN levels l ON l.id=s.level_id "
                "JOIN books b ON b.id=l.book_id WHERE s.qty>0 AND COALESCE(l.archived,0)=0 AND COALESCE(b.archived,0)=0 "
                "ORDER BY b.name, l.name")
    if not data:
        return None
    return kb([(f"{r['book']} / {r['level']} — {r['qty']} ta", f"{prefix}:{r['id']}") for r in data])


def filial_level_buttons(filial, prefix):
    """Filialda bor kitob darajalari (qaytarish va sotish uchun)."""
    data = rows("SELECT l.id, b.name AS book, l.name AS level, s.qty FROM filial_stock s JOIN levels l ON l.id=s.level_id "
                "JOIN books b ON b.id=l.book_id WHERE s.filial=? AND s.qty>0 ORDER BY b.name, l.name", (filial,))
    if not data:
        return None
    return kb([(f"{r['book']} / {r['level']} — {r['qty']} ta", f"{prefix}:{r['id']}") for r in data])


# =====================================================================
# Matnli hisobotlar
# =====================================================================
def filial_summary(t: Tx, filial, prefix=""):
    """Filialning davr bo'yicha ko'rsatkichlari. prefix='' — hamma vaqt."""
    like = (prefix + "%",)
    g = t.one("SELECT COALESCE(SUM(CASE WHEN kind='give' OR (kind='cancel' AND qty<0) THEN qty ELSE 0 END),0) AS given, "
              "COALESCE(SUM(CASE WHEN kind='return' OR (kind='cancel' AND qty>0) THEN -qty ELSE 0 END),0) AS returned, "
              "COALESCE(SUM(total),0) AS total FROM book_gives WHERE filial=? AND dt LIKE ?", (filial,) + like)
    s = t.one("SELECT COALESCE(SUM(qty),0) AS qty, COALESCE(SUM(total),0) AS total FROM filial_sales "
              "WHERE filial=? AND dt LIKE ?", (filial,) + like)
    paid = _num(t.val("SELECT COALESCE(SUM(amount),0) AS v FROM filial_payments WHERE filial=? AND dt LIKE ?",
                      (filial,) + like))
    stock = int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_stock WHERE filial=?", (filial,)) or 0)
    return {
        "given": int(g["given"]), "returned": int(g["returned"]), "given_sum": _num(g["total"]),
        "sold": int(s["qty"]), "sold_sum": _num(s["total"]), "paid": paid,
        "stock": stock, "debt": filial_debt(t, filial),
    }


def payments_lines(t: Tx, prefix="", filial=None, limit=None) -> list:
    """Qarz to'lovlari ro'yxati (sana bilan)."""
    q = "SELECT dt, filial, amount, debt_after, kind FROM filial_payments WHERE dt LIKE ?"
    args = [prefix + "%"]
    if filial:
        q += " AND filial=?"
        args.append(filial)
    q += " ORDER BY id DESC"
    if limit:
        q += f" LIMIT {int(limit)}"
    return [f"{fmt_dt(r['dt'])} — {'' if filial else r['filial'] + ': '}{pay_kind_label(r['kind'], r['amount'])}, "
            f"qolgan qarz {debt_label(r['debt_after'])}" for r in t.all(q, tuple(args))]


def pay_kind_label(kind, amount) -> str:
    amount = _num(amount)
    if kind == "cancel":
        return f"to'lov bekor qilindi ({fmt_money(-amount)})"
    if kind == "fix":
        return f"to'lov tuzatildi ({'+' if amount >= 0 else '−'}{fmt_money(abs(amount))})"
    return f"{fmt_money(amount)} to'landi"


GIVE_KIND_UZ = {"give": "berildi", "return": "qaytarildi", "cancel": "bekor qilish"}


def boss_today_text() -> str:
    tp = today_prefix()
    lines, tot = [], {"paid": 0, "given": 0, "given_sum": 0, "sold": 0, "sold_sum": 0, "debt": 0, "stock": 0}
    with tx() as t:
        for f in FILIALS:
            s = filial_summary(t, f, tp)
            for k in tot:
                tot[k] += s[k]
            lines.append(f"• {f}: olgan {s['given']} ta | sotgan {s['sold']} ta ({fmt_money(s['sold_sum'])}) | "
                         f"to'lagan {fmt_money(s['paid'])} | qolgan {s['stock']} ta | qarz {debt_label(s['debt'])}")
        central = int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM book_stock") or 0)
        pays = payments_lines(t, tp)
    text = (f"📊 Bugungi natija ({now_dt().strftime('%d.%m.%Y')})\n\n"
            f"💳 Bugun to'langan qarz: {fmt_money(tot['paid'])}\n"
            f"🚚 Filiallarga berilgan: {tot['given']} ta ({fmt_money(tot['given_sum'])})\n"
            f"🛍 Filiallarda sotilgan: {tot['sold']} ta ({fmt_money(tot['sold_sum'])})\n"
            f"💳 Filiallarning umumiy qarzi: {debt_label(tot['debt'])}\n"
            f"📦 Kitoblar: omborda {central} ta, filiallarda {tot['stock']} ta\n\n"
            "Filiallar bo'yicha:\n" + "\n".join(lines))
    if pays:
        text += "\n\n💳 Bugungi qarz to'lovlari:\n" + "\n".join(pays)
    new_orders = rows("SELECT * FROM orders WHERE status='new' ORDER BY deliver_date, id")
    today_orders = int(val("SELECT COUNT(*) AS v FROM orders WHERE dt LIKE ?", (tp + "%",)) or 0)
    text += f"\n\n🛒 Bugun tushgan zakaslar: {today_orders} ta. Bajarilmagan: {len(new_orders)} ta"
    if new_orders:
        text += "\n" + "\n".join(order_line(r) for r in new_orders[:20])
    fx_today = int(val("SELECT COUNT(*) AS v FROM sale_fixes WHERE done_dt LIKE ? AND status='done'", (tp + "%",)) or 0)
    fx_new = int(val("SELECT COUNT(*) AS v FROM sale_fixes WHERE status='new'") or 0)
    text += f"\n\n✏️ Bugun tuzatilgan sotuvlar: {fx_today} ta. Kutilayotgan so'rovlar: {fx_new} ta"
    return text


def debtors_text() -> str:
    with tx() as t:
        data = sorted(((f, filial_debt(t, f)) for f in FILIALS), key=lambda x: -x[1])
    debtors = [(f, d) for f, d in data if d > 0]
    if not debtors:
        return "💳 Qarzdor filial yo'q. ✅"
    total = sum(d for _, d in debtors)
    return ("💳 Qarzdor filiallar:\n\n" + "\n".join(f"{i}. {f} — {fmt_money(d)}" for i, (f, d) in enumerate(debtors, 1))
            + f"\n\nJami qarz: {fmt_money(total)}")


def stock_overview_text() -> str:
    data = rows("SELECT l.id, b.name AS book, l.name AS level, COALESCE(s.qty,0) AS central, l.sell_price, "
                "COALESCE((SELECT SUM(fs.qty) FROM filial_stock fs WHERE fs.level_id=l.id),0) AS in_filials "
                "FROM levels l JOIN books b ON b.id=l.book_id LEFT JOIN book_stock s ON s.level_id=l.id "
                "WHERE COALESCE(l.archived,0)=0 AND COALESCE(b.archived,0)=0 ORDER BY b.name, l.name")
    if not data:
        return "📦 Hali kitob yo'q."
    lines = ["📦 Kitoblar qoldig'i (ombor + filiallar):\n"]
    tc = tf = 0
    for r in data:
        c, f = int(r["central"]), int(r["in_filials"])
        tc, tf = tc + c, tf + f
        lines.append(f"• {r['book']} / {r['level']} — omborda {c} ta, filiallarda {f} ta, jami {c + f} ta")
    lines.append(f"\nJami: omborda {tc} ta, filiallarda {tf} ta, hammasi {tc + tf} ta")
    with tx() as t:
        per = [(fl, int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_stock WHERE filial=?", (fl,)) or 0))
               for fl in FILIALS]
    lines.append("\nFiliallar bo'yicha:")
    lines += [f"• {fl}: {q} ta" for fl, q in per]
    return "\n".join(lines)


def central_stock_text() -> str:
    data = rows("SELECT b.name AS book, l.name AS level, COALESCE(s.qty,0) AS qty, l.buy_price, l.sell_price "
                "FROM levels l JOIN books b ON b.id=l.book_id LEFT JOIN book_stock s ON s.level_id=l.id "
                "WHERE COALESCE(l.archived,0)=0 AND COALESCE(b.archived,0)=0 ORDER BY b.name, l.name")
    parts = ["📦 Markaziy ombor", "\n📚 Kitoblar:"]
    parts += [f"• {r['book']} / {r['level']} — {r['qty']} ta | olish {fmt_money(r['buy_price'])} | "
              f"sotish {fmt_money(r['sell_price'])}" for r in data] or ["Bo'sh"]
    return "\n".join(parts)


def filials_status_text() -> str:
    lines = ["🏢 Filiallar holati:\n"]
    with tx() as t:
        for f in FILIALS:
            s = filial_summary(t, f)
            lines.append(f"• {f}: kitob {s['stock']} ta | sotgan {s['sold']} ta | to'lagan {fmt_money(s['paid'])} | "
                         f"qarz {debt_label(s['debt'])}")
    return "\n".join(lines)


def filial_books_text(filial) -> str:
    data = rows("SELECT l.id, b.name AS book, l.name AS level, s.qty FROM filial_stock s JOIN levels l ON l.id=s.level_id "
                "JOIN books b ON b.id=l.book_id WHERE s.filial=? AND s.qty>0 ORDER BY b.name, l.name", (filial,))
    with tx() as t:
        debt = filial_debt(t, filial)
        if not data:
            return f"📚 {filial}: kitob qolmagan.\n💳 Qarz: {debt_label(debt)}"
        lines, total, value = [], 0, 0.0
        for r in data:
            q, v = int(r["qty"]), filial_stock_value(t, filial, r["id"])
            total, value = total + q, value + v
            mv = level_moves(t, filial, r["id"])
            lines.append(f"• {r['book']} / {r['level']}\n   kirim {mv['in']} ta, qaytarilgan {mv['ret']} ta, sotilgan {mv['sold']} ta, "
                         f"qoldiq {q} ta\n   {lots_text(t, filial, r['id']) or str(q) + ' ta'} = {fmt_money(v)}")
    return (f"📚 {filial} kitoblari:\n\n" + "\n".join(lines) +
            f"\n\nJami: {total} ta kitob ({fmt_money(value)})\n💳 Qarz: {debt_label(debt)}")


def level_moves(t: Tx, filial, level_id) -> dict:
    g = t.one("SELECT COALESCE(SUM(CASE WHEN kind='give' OR (kind='cancel' AND qty<0) THEN qty ELSE 0 END),0) AS i, "
              "COALESCE(SUM(CASE WHEN kind='return' OR (kind='cancel' AND qty>0) THEN -qty ELSE 0 END),0) AS r "
              "FROM book_gives WHERE filial=? AND level_id=?", (filial, level_id))
    sold = t.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_sales WHERE filial=? AND level_id=?", (filial, level_id))
    return {"in": int(g["i"]), "ret": int(g["r"]), "sold": int(sold or 0)}


def filial_debt_text(filial) -> str:
    with tx() as t:
        s = filial_summary(t, filial)
        ops = t.all("SELECT dt, kind AS k, book_name, level_name, qty, total AS amount FROM book_gives WHERE filial=? "
                    "UNION ALL SELECT dt, 'pay' AS k, '' AS book_name, '' AS level_name, 0 AS qty, amount "
                    "FROM filial_payments WHERE filial=? "
                    "UNION ALL SELECT dt, 'sale' AS k, book_name, level_name, qty, total AS amount "
                    "FROM filial_sales WHERE filial=? ORDER BY dt DESC LIMIT 15", (filial, filial, filial))
    lines = [f"💳 {filial} qarzi: {debt_label(s['debt'])}\n",
             f"📥 Jami olingan kitoblar (qaytarilgani ayrilgan): {fmt_money(s['given_sum'])}",
             f"✅ Jami to'langan qarz: {fmt_money(s['paid'])}",
             f"💳 Qolgan qarz: {debt_label(s['debt'])}",
             f"\n🛍 Jami sotilgan kitoblar: {s['sold']} ta ({fmt_money(s['sold_sum'])})",
             f"📚 Hozir filialda: {s['stock']} ta kitob",
             "ℹ️ Qarz kitob sotilganda emas, nazoratchiga to'lov qilinganda kamayadi.",
             "\nOxirgi amallar:"]
    for o in ops:
        if o["k"] == "pay":
            lines.append(f"{o['dt'][:16]} — 💳 qarz to'lovi: {fmt_money(o['amount'])}")
        elif o["k"] == "cancel":
            lines.append(f"{o['dt'][:16]} — ❎ bekor qilindi {o['book_name']} / {o['level_name']} "
                         f"({'+' if _num(o['amount']) >= 0 else '−'}{fmt_money(abs(_num(o['amount'])))})")
        elif o["k"] == "sale":
            lines.append(f"{o['dt'][:16]} — 🛍 sotildi {o['book_name']} / {o['level_name']} {o['qty']} ta "
                         f"({fmt_money(o['amount'])})")
        elif int(o["qty"]) < 0:
            lines.append(f"{o['dt'][:16]} — ↩️ qaytarildi {o['book_name']} / {o['level_name']} {-int(o['qty'])} ta "
                         f"({fmt_money(-_num(o['amount']))})")
        else:
            lines.append(f"{o['dt'][:16]} — 📥 olindi {o['book_name']} / {o['level_name']} {o['qty']} ta "
                         f"({fmt_money(o['amount'])})")
    if not ops:
        lines.append("Hali yo'q")
    return "\n".join(lines)


def filial_today_text(filial) -> str:
    with tx() as t:
        s = filial_summary(t, filial, today_prefix())
        sales = t.all("SELECT dt, book_name, level_name, qty, total FROM filial_sales WHERE filial=? AND dt LIKE ? "
                      "ORDER BY id", (filial, today_prefix() + "%"))
    lines = [f"📊 {filial} — bugun ({now_dt().strftime('%d.%m.%Y')})\n",
             f"📥 Olingan kitoblar: {s['given']} ta ({fmt_money(s['given_sum'])})",
             f"🛍 Sotilgan: {s['sold']} ta ({fmt_money(s['sold_sum'])})",
             f"💳 Bugun to'langan qarz: {fmt_money(s['paid'])}",
             f"📚 Hozir qolgan kitob: {s['stock']} ta", f"💳 Qarz: {debt_label(s['debt'])}"]
    if sales:
        lines.append("\nSotuvlar:")
        lines += [f"{r['dt'][11:16]} — {r['book_name']} / {r['level_name']}, {r['qty']} ta, {fmt_money(r['total'])}"
                  for r in sales]
    return "\n".join(lines)


def filial_detail_text(filial) -> str:
    with tx() as t:
        d, m, a = filial_summary(t, filial, today_prefix()), filial_summary(t, filial, month_prefix()), filial_summary(t, filial)
        pays = payments_lines(t, "", filial, limit=10)
    parts = [f"🏢 {filial}\n", f"💳 Qarz: {debt_label(a['debt'])}", f"📚 Qolgan kitob: {a['stock']} ta\n"]
    for title, s in (("Bugun", d), ("Shu oy", m), ("Hamma vaqt", a)):
        parts.append(f"{title}: olgan {s['given']} ta ({fmt_money(s['given_sum'])}), sotgan {s['sold']} ta "
                     f"({fmt_money(s['sold_sum'])}), qarz to'lagan {fmt_money(s['paid'])}")
    parts.append("\n💳 Oxirgi qarz to'lovlari:")
    parts += pays or ["Hali yo'q"]
    return "\n".join(parts) + "\n\n" + filial_books_text(filial)


def overall_text() -> str:
    with tx() as t:
        out = ["📈 Umumiy natija\n"]
        for title, prefix in (("Shu oy", month_prefix()), ("Hamma vaqt", "")):
            tot = {"given": 0, "given_sum": 0, "returned": 0, "sold": 0, "sold_sum": 0, "paid": 0}
            for f in FILIALS:
                s = filial_summary(t, f, prefix)
                for k in tot:
                    tot[k] += s[k]
            out.append(f"{title}:\n🚚 Berilgan: {tot['given']} ta, qaytarilgan: {tot['returned']} ta "
                       f"(sof {fmt_money(tot['given_sum'])})\n🛍 Sotilgan: {tot['sold']} ta ({fmt_money(tot['sold_sum'])})\n"
                       f"💳 To'langan qarz: {fmt_money(tot['paid'])}\n")
        debt = sum(filial_debt(t, f) for f in FILIALS)
        cw = t.one("SELECT COALESCE(SUM(s.qty),0) AS q, COALESCE(SUM(s.qty*l.buy_price),0) AS b, "
                   "COALESCE(SUM(s.qty*l.sell_price),0) AS sv FROM book_stock s JOIN levels l ON l.id=s.level_id")
        fq = int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_stock") or 0)
        days = []
        for i in range(6, -1, -1):
            d = (now_dt() - timedelta(days=i)).strftime("%Y-%m-%d")
            gv = _num(t.val("SELECT COALESCE(SUM(total),0) AS v FROM book_gives WHERE dt LIKE ?", (d + "%",)))
            sl = t.one("SELECT COALESCE(SUM(qty),0) AS q, COALESCE(SUM(total),0) AS s FROM filial_sales WHERE dt LIKE ?", (d + "%",))
            pd = _num(t.val("SELECT COALESCE(SUM(amount),0) AS v FROM filial_payments WHERE dt LIKE ?", (d + "%",)))
            days.append(f"{d[8:10]}.{d[5:7]}: berildi {fmt_money(gv)} | sotildi {int(sl['q'])} ta ({fmt_money(sl['s'])}) | "
                        f"to'lov {fmt_money(pd)}")
    out.append(f"🏢 Faol filiallar: {len(FILIALS)} ta")
    out.append(f"💳 Filiallarning umumiy qarzi: {debt_label(debt)}")
    out.append(f"📦 Omborda: {int(cw['q'])} ta kitob (olish narxida {fmt_money(cw['b'])}, sotish narxida {fmt_money(cw['sv'])})")
    out.append(f"🏢 Filiallarda: {fq} ta kitob")
    out.append("\n📅 Oxirgi 7 kun:")
    out += days
    return "\n".join(out)


# =====================================================================
# Excel
# =====================================================================
def style_sheet(ws, header_row=1):
    fill = PatternFill("solid", fgColor="1F4E78")
    thin = Side(style="thin", color="CCCCCC")
    border = Border(top=thin, left=thin, right=thin, bottom=thin)
    for row in ws.iter_rows():
        for c in row:
            c.border = border
            c.alignment = Alignment(vertical="center")
            if row[0].value == "JAMI":
                c.font = Font(bold=True)
    for c in ws[header_row]:
        c.fill, c.font, c.alignment = fill, Font(color="FFFFFF", bold=True), Alignment(horizontal="center", wrap_text=True)
    for col in ws.columns:
        width = max((len(f"{c.value:,.0f} so'm") if isinstance(c.value, (int, float)) and c.number_format == MONEY_FORMAT
                     else len(str(c.value or ""))) for c in col)
        ws.column_dimensions[col[0].column_letter].width = max(10, min(40, width + 2))


def add_sheet(wb, title, headers, data, money_cols=(), total_cols=()):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for r in data:
        ws.append(list(r))
    if total_cols and data:
        ws.append([])
        tot = ["JAMI"] + [""] * (len(headers) - 1)
        for i in total_cols:
            tot[i - 1] = sum(_num(r[i - 1]) for r in data)
        ws.append(tot)
    for row in ws.iter_rows(min_row=2):
        for i in money_cols:
            if isinstance(row[i - 1].value, (int, float)):
                row[i - 1].number_format = MONEY_FORMAT
    style_sheet(ws)
    return ws


def add_inventory_sheet(wb, filial=None):
    """Filiallar ombori (hozir): kitob, daraja, filial, kirim, qaytarilgan, sotuv, qoldiq, qiymat."""
    out = []
    with tx() as t:
        for f in ([filial] if filial else FILIALS):
            for r in t.all("SELECT DISTINCT g.level_id, l.name AS level, b.name AS book FROM book_gives g "
                           "JOIN levels l ON l.id=g.level_id JOIN books b ON b.id=l.book_id WHERE g.filial=? "
                           "ORDER BY b.name, l.name", (f,)):
                mv = level_moves(t, f, r["level_id"])
                q = filial_qty(t, f, r["level_id"])
                out.append([r["book"], r["level"], f, mv["in"], mv["ret"], mv["sold"], q,
                            filial_stock_value(t, f, r["level_id"])])
    add_sheet(wb, "Filiallar ombori", ["Kitob", "Daraja", "Filial", "Kirim", "Qaytarilgan (chiqim)", "Sotuv", "Qoldiq",
                                       "Qoldiq qiymati"], out, money_cols=(8,), total_cols=(4, 5, 6, 7, 8))


def journal_note(r, prefix) -> str:
    keys = r.keys()
    note = (r["note"] or "") if "note" in keys else ""
    if r["ref_id"]:
        return f"asl amal {prefix}-{r['ref_id']}" + (f"; sabab: {note}" if note else "")
    return "bekor qilingan" if r["cancelled"] else note


def add_journal_sheet(wb, period_prefix: str, filial=None):
    """Amallar jurnali (TTZ 6): har bir amal — ID, turi, filial, kitob, daraja, miqdor, narx, summa, sana, kim, izoh."""
    like, data = period_prefix + "%", []
    fw, fa = (" AND filial=?", (filial,)) if filial else ("", ())
    for r in rows("SELECT * FROM book_gives WHERE dt LIKE ?" + fw, (like,) + fa):
        kind = {"return": "Kitob qaytarish", "cancel": "Bekor qilish (berish/qaytarish)"}.get(r["kind"], "Filialga berish")
        data.append([r["dt"], f"B-{r['id']}", kind, r["filial"], r["book_name"], r["level_name"], int(r["qty"]),
                     _num(r["price"]), _num(r["total"]), r["user_name"] or "", journal_note(r, "B")])
    for r in rows("SELECT * FROM filial_sales WHERE dt LIKE ?" + fw, (like,) + fa):
        data.append([r["dt"], f"S-{r['id']}", {"cancel": "Sotuvni bekor qilish", "fix": "Sotuv tuzatildi (eski yozuv)"}.get(r["kind"], "O'quvchiga sotuv"),
                     r["filial"], r["book_name"], r["level_name"], int(r["qty"]), _num(r["price"]), _num(r["total"]),
                     r["user_name"] or "", journal_note(r, "S")])
    for r in rows("SELECT * FROM filial_payments WHERE dt LIKE ?" + fw, (like,) + fa):
        kind = {"cancel": "To'lovni bekor qilish", "fix": "To'lov tuzatish"}.get(r["kind"], "Qarz to'lovi")
        note = r["note"] or (f"asl amal P-{r['ref_id']}" if r["ref_id"] else ("bekor qilingan" if r["cancelled"] else ""))
        data.append([r["dt"], f"P-{r['id']}", kind, r["filial"], "", "", "", "", _num(r["amount"]), r["user_name"] or "", note])
    if not filial:
        for r in rows("SELECT * FROM stock_ins WHERE dt LIKE ?", (like,)):
            data.append([r["dt"], f"K-{r['id']}", "Ombor kirimini bekor qilish" if r["ref_id"] else "Omborga kirim", "Ombor",
                         r["book_name"], r["level_name"], int(r["qty"]), "", "", r["user_name"] or "", journal_note(r, "K")])
    data.sort(key=lambda x: str(x[0]), reverse=True)
    add_sheet(wb, "Amallar jurnali", ["Sana", "Amal ID", "Turi", "Filial", "Kitob", "Daraja", "Miqdor", "Narx", "Summa",
                                      "Kim bajardi", "Izoh"], data, money_cols=(8, 9))


def build_report(period_prefix: str, label: str):
    """Ko'p varaqli Excel. period_prefix: '' (hammasi), 'YYYY-MM' yoki 'YYYY-MM-DD'."""
    like = (period_prefix + "%",)
    wb = Workbook()
    wb.remove(wb.active)
    with tx() as t:
        summ = []
        for f in FILIALS:
            s = filial_summary(t, f, period_prefix)
            summ.append([f, s["given"], s["given_sum"], s["returned"], s["sold"], s["sold_sum"], s["paid"],
                         s["stock"], s["debt"]])
    add_sheet(wb, "Filiallar", ["Filial", "Olgan (ta)", "Olgan (sof summa)", "Qaytargan (ta)", "Sotgan (ta)",
                                "Sotuv summasi", "To'langan qarz", "Hozir qolgan (ta)", "Hozirgi qarz"],
              summ, money_cols=(3, 6, 7, 9), total_cols=(2, 3, 4, 5, 6, 7, 8, 9))
    gives = rows("SELECT dt, filial, book_name, level_name, kind, qty, price, total, user_name FROM book_gives "
                 "WHERE dt LIKE ? ORDER BY id DESC", like)
    add_sheet(wb, "Berilgan kitoblar", ["Sana", "Filial", "Kitob", "Daraja", "Turi", "Soni", "Narx", "Summa", "Kim kiritdi"],
              [[r["dt"], r["filial"], r["book_name"], r["level_name"], GIVE_KIND_UZ.get(r["kind"], "berildi"),
                int(r["qty"]), _num(r["price"]), _num(r["total"]), r["user_name"] or ""] for r in gives],
              money_cols=(7, 8), total_cols=(6, 8))
    sales = rows("SELECT id, dt, filial, book_name, level_name, qty, price, total, user_name, kind FROM filial_sales "
                 "WHERE dt LIKE ? ORDER BY id DESC", like)
    add_sheet(wb, "Filial sotuvlari", ["ID", "Sana", "Filial", "Kitob", "Daraja", "Turi", "Soni", "Narx", "Summa", "Kim kiritdi"],
              [[r["id"], r["dt"], r["filial"], r["book_name"], r["level_name"],
                {"cancel": "bekor qilish", "fix": "tuzatish"}.get(r["kind"], "sotuv"), int(r["qty"]), _num(r["price"]), _num(r["total"]),
                r["user_name"] or ""] for r in sales], money_cols=(8, 9), total_cols=(7, 9))
    pays = rows("SELECT id, dt, filial, amount, debt_after, user_name, kind, note FROM filial_payments WHERE dt LIKE ? "
                "ORDER BY id DESC", like)
    add_sheet(wb, "Qarz to'lovlari", ["ID", "Sana", "Vaqt", "Filial", "Turi", "Oldingi qarz", "To'langan summa",
                                      "Qolgan qarz (to'lovdan keyin)", "Izoh", "Kim kiritdi"],
              [[r["id"], str(r["dt"])[:10], str(r["dt"])[11:16], r["filial"],
                {"cancel": "bekor qilish", "fix": "tuzatish"}.get(r["kind"], "to'lov"),
                _num(r["debt_after"]) + _num(r["amount"]), _num(r["amount"]), _num(r["debt_after"]), r["note"] or "",
                r["user_name"] or ""] for r in pays],
              money_cols=(6, 7, 8), total_cols=(7,))
    fixes = rows("SELECT dt, filial, pay_dt, old_amount, new_amount, reason, user_name FROM payment_fixes WHERE dt LIKE ? "
                 "ORDER BY id DESC", like)
    if fixes:
        add_sheet(wb, "To'lov tuzatishlari", ["Tuzatilgan sana", "Filial", "To'lov sanasi", "Eski summa", "Yangi summa",
                                              "Sabab", "Kim tuzatdi"],
                  [[r["dt"], r["filial"], r["pay_dt"], _num(r["old_amount"]), _num(r["new_amount"]), r["reason"],
                    r["user_name"] or ""] for r in fixes], money_cols=(4, 5))
    ph = rows("SELECT * FROM price_history WHERE dt LIKE ? ORDER BY id DESC", like)
    if ph:
        add_sheet(wb, "Narx tarixi", ["Sana", "Kitob", "Daraja", "Eski olish", "Eski sotish", "Yangi olish", "Yangi sotish", "Kim"],
                  [[r["dt"], r["book_name"], r["level_name"], _num(r["old_buy"]), _num(r["old_sell"]), _num(r["new_buy"]),
                    _num(r["new_sell"]), r["user_name"] or ""] for r in ph], money_cols=(4, 5, 6, 7))
    stock = rows("SELECT b.name AS book, l.name AS level, COALESCE(s.qty,0) AS central, "
                 "COALESCE((SELECT SUM(fs.qty) FROM filial_stock fs WHERE fs.level_id=l.id),0) AS fil, l.buy_price, l.sell_price "
                 "FROM levels l JOIN books b ON b.id=l.book_id LEFT JOIN book_stock s ON s.level_id=l.id ORDER BY b.name, l.name")
    add_sheet(wb, "Kitob qoldig'i (hozir)", ["Kitob", "Daraja", "Omborda", "Filiallarda", "Jami", "Olish narxi", "Sotish narxi"],
              [[r["book"], r["level"], int(r["central"]), int(r["fil"]), int(r["central"]) + int(r["fil"]),
                _num(r["buy_price"]), _num(r["sell_price"])] for r in stock], money_cols=(6, 7), total_cols=(3, 4, 5))
    add_inventory_sheet(wb)
    orders = rows("SELECT * FROM orders WHERE dt LIKE ? ORDER BY id DESC", like)
    add_sheet(wb, "Zakaslar", ["ID", "Zakas sanasi", "Filial", "Kitob (fan)", "Kitob nomi", "Soni", "Yetkazish sanasi",
                               "Holat", "Berildi (ta)", "Izoh", "Zakas bergan", "Ko'rib chiqdi", "Ko'rib chiqilgan sana"],
              [[r["id"], r["dt"], r["filial"], r["book_name"], r["level_name"], int(r["qty"]), r["deliver_date"],
                ORDER_STATUS_UZ.get(r["status"], r["status"]).split(" ", 1)[-1], r["given_qty"] or "", r["note"] or "",
                r["user_name"] or "", r["done_by"] or "", r["done_dt"] or ""] for r in orders], total_cols=(6,))
    fixes = rows("SELECT * FROM sale_fixes WHERE dt LIKE ? ORDER BY id DESC", like)
    with tx() as t:
        fix_data = [[q["id"], q["dt"], q["filial"], f"S-{q['sale_id']}", q["sale_text"] or "",
                     FIX_FIELDS.get(q["field"], q["field"]).split(" ", 1)[-1], fix_val_text(t, q["field"], q["old_val"]),
                     fix_val_text(t, q["field"], q["new_val"]),
                     fix_val_text(t, q["field"], q["final_val"]) if q["status"] == "done" else "",
                     FIX_STATUS_UZ.get(q["status"], q["status"]).split(" ", 1)[-1], q["user_name"] or "",
                     q["done_by"] or "", q["done_dt"] or "", q["note"] or ""] for q in fixes]
    add_sheet(wb, "Tuzatishlar", ["ID", "So'rov sanasi", "Filial", "Sotuv", "Sotuv (asl)", "Nima", "Eski", "So'ralgan",
                                  "Tuzatildi", "Holat", "So'radi", "Ko'rib chiqdi", "Ko'rib chiqilgan sana", "Izoh"], fix_data)
    add_journal_sheet(wb, period_prefix)
    buf = io.BytesIO()
    wb.save(buf)
    return f"hisobot_{label}_{now_dt().strftime('%Y%m%d_%H%M')}.xlsx", buf.getvalue()


async def send_report(m: Message, period_prefix: str, label: str, caption: str, markup):
    name, data = build_report(period_prefix, label)
    await m.answer_document(BufferedInputFile(data, filename=name), caption=caption, reply_markup=markup)


# =====================================================================
# Umumiy: start, kirish, chiqish
# =====================================================================
@public_r.message(CommandStart())
async def start(m: Message, state: FSMContext, role: Optional[str], filial: Optional[str]):
    await state.clear()
    if role == ROLE_FILIAL:
        await m.answer(f"Xush kelibsiz, {filial_title(filial)} filialiga! 👋", reply_markup=filial_kb())
    elif role:
        await m.answer(f"Assalomu alaykum! Siz {ROLE_NAMES[role]} sifatida kirgansiz.", reply_markup=role_kb(role))
    else:
        await m.answer("Assalomu alaykum! Bo'limni tanlang:", reply_markup=main_kb())


@public_r.message(Command("admin"))
async def admin_cmd(m: Message, state: FSMContext, role: Optional[str]):
    await choose_role(m, state, role, ROLE_ADMIN)


@public_r.message(F.text.in_(set(ROLE_BUTTONS)))
async def choose_role(m: Message, state: FSMContext, role: Optional[str], want: Optional[str] = None):
    want = want or ROLE_BUTTONS[m.text]
    await state.clear()
    if role == want:
        await m.answer(f"Siz allaqachon {ROLE_NAMES[want]} sifatida kirgansiz.", reply_markup=role_kb(want))
        return
    if not role_configured(want):
        msg = ("⚠️ Filial loginlari hali kiritilmagan. Rahbar «🔑 Filial loginlari» bo'limida kiritishi kerak."
               if want == ROLE_FILIAL else "⚠️ Bu bo'lim uchun login/parol serverda sozlanmagan.")
        await m.answer(msg, reply_markup=main_kb())
        return
    wait = login_blocked_for(m.from_user.id)
    if wait:
        await m.answer(f"⛔ Juda ko'p xato urinish. {wait // 60 + 1} daqiqadan keyin qayta urinib ko'ring.")
        return
    await state.update_data(want=want)
    await state.set_state(LoginState.login)
    await m.answer(f"{'🛡 Admin panel' if want == ROLE_ADMIN else m.text}\nLogin kiriting:")


@public_r.message(LoginState.login)
async def login_input(m: Message, state: FSMContext):
    await state.update_data(login=(m.text or "").strip())
    await state.set_state(LoginState.password)
    await m.answer("Parol kiriting:")


@public_r.message(LoginState.password)
async def password_input(m: Message, state: FSMContext):
    d = await state.get_data()
    want, uid, pwd = d.get("want"), m.from_user.id, (m.text or "").strip()
    try:
        await m.delete()  # parol chatda qolmasin
    except Exception:
        pass
    await state.clear()
    if login_blocked_for(uid):
        await m.answer("⛔ Juda ko'p xato urinish. Keyinroq urinib ko'ring.", reply_markup=main_kb())
        return
    ok, filial, login = check_login(want, d.get("login", ""), pwd) if want else (False, None, None)
    if not ok:
        register_failed_login(uid)
        log.warning("Xato login urinishi: user_id=%s role=%s", uid, want)
        await m.answer("❌ Login yoki parol xato.", reply_markup=main_kb())
        return
    FAILED_LOGINS.pop(uid, None)
    set_session(uid, want, filial, login)
    log.info("Kirish: user_id=%s role=%s filial=%s login=%s", uid, want, filial, login)
    if want == ROLE_FILIAL:
        await m.answer(f"✅ Xush kelibsiz, {filial_title(filial)} filialiga! 👋", reply_markup=filial_kb())
    else:
        await m.answer(f"✅ Xush kelibsiz! Siz {ROLE_NAMES[want]} bo'limidasiz.", reply_markup=role_kb(want))


@public_r.message(F.text == BTN_EXIT)
async def logout(m: Message, state: FSMContext):
    await state.clear()
    set_session(m.from_user.id, None)
    await m.answer("Tizimdan chiqdingiz. Bo'limni tanlang:", reply_markup=main_kb())


# =====================================================================
# FILIAL bo'limi
# =====================================================================
@filial_r.message(F.text == BTN_BACK)
async def f_back(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Filial menyusi:", reply_markup=filial_kb())


@filial_r.message(F.text == BTN_F_BOOKS)
async def f_books(m: Message, state: FSMContext, filial: str):
    await state.clear()
    await send_long(m, filial_books_text(filial), reply_markup=filial_kb())


@filial_r.message(F.text == BTN_F_DEBT)
async def f_debt(m: Message, state: FSMContext, filial: str):
    await state.clear()
    await send_long(m, filial_debt_text(filial), reply_markup=filial_kb())


@filial_r.message(F.text == BTN_F_TODAY)
async def f_today(m: Message, state: FSMContext, filial: str):
    await state.clear()
    await send_long(m, filial_today_text(filial), reply_markup=filial_kb())


@filial_r.message(F.text == BTN_F_SELL)
async def f_sell(m: Message, state: FSMContext, filial: str):
    await state.clear()
    markup = filial_level_buttons(filial, "fsell")
    await m.answer("Qaysi kitob sotildi?" if markup else "Filialda sotiladigan kitob yo'q.",
                   reply_markup=markup or filial_kb())


@filial_r.callback_query(F.data.startswith("fsell:"))
async def f_sell_pick(c: CallbackQuery, state: FSMContext, filial: str):
    lid = int(c.data.split(":")[1])
    with tx() as t:
        lev, left, price = level_info(t, lid), filial_qty(t, filial, lid), filial_price(t, filial, lid)
    if not lev or left <= 0:
        await c.message.answer("Bu kitob filialda qolmagan.", reply_markup=filial_kb())
        return
    await state.update_data(level_id=lid)
    await state.set_state(FilialForm.qty)
    await safe_edit(c, f"📚 {lev['book_name']} / {lev['name']}\nNarxi: {fmt_money(price)}. Filialda {left} ta bor.\n"
                       "Nechta sotildi?")


@filial_r.message(FilialForm.qty, NOT_MENU)
async def f_sell_qty(m: Message, state: FSMContext, filial: str):
    qty = parse_qty(m.text)
    if qty is None:
        await m.answer("Faqat 0 dan katta butun son yozing.")
        return
    lid = (await state.get_data()).get("level_id")
    try:
        with tx() as t:
            lev = level_info(t, lid)
            if not lev:
                raise UserError("❌ Kitob topilmadi.")
            take_filial(t, filial, lid, qty)
            sid = t.insert("INSERT INTO filial_sales(dt,filial,level_id,book_name,level_name,qty,price,total,user_id,user_name,"
                           "kind) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           (now(), filial, lid, lev["book_name"], lev["name"], qty, 0, 0, m.from_user.id, user_name(m), "sale"))
            total = lots_take(t, "sale", sid, filial, lid, qty)
            price = round(total / qty, 2)
            t.run("UPDATE filial_sales SET price=?, total=? WHERE id=?", (price, total, sid))
            left = filial_qty(t, filial, lid)
            debt = filial_debt(t, filial)
    except UserError as e:
        if e.retry:
            await m.answer(e.text)
            return
        await state.clear()
        await m.answer(e.text, reply_markup=filial_kb())
        return
    await state.clear()
    await m.answer(f"✅ Sotildi: {lev['book_name']} / {lev['name']}, {qty} ta = {fmt_money(total)}\n"
                   f"📚 Qoldi: {left} ta\n💳 Qarzingiz: {debt_label(debt)} (qarz nazoratchiga to'lov qilinganda kamayadi)", reply_markup=filial_kb())


HIST_PERIODS = {"d": "Bugun", "m": "Shu oy", "p": "O'tgan oy", "a": "Hamma vaqt"}


@filial_r.message(F.text == BTN_F_HIST)
async def f_hist(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("🧾 Sotuvlar tarixi — qaysi davr?",
                   reply_markup=kb([(f"📅 {t}", f"fhist:{c}") for c, t in HIST_PERIODS.items()], 2))


@filial_r.callback_query(F.data.startswith("fhist:"))
async def f_hist_send(c: CallbackQuery, filial: str):
    code = c.data.split(":")[1]
    if code not in HIST_PERIODS:
        return
    prefix = today_prefix() if code == "d" else akt_prefix(code)
    like = prefix + "%"
    data = rows("SELECT id, dt, book_name, level_name, qty, price, total, user_name, kind FROM filial_sales "
                "WHERE filial=? AND dt LIKE ? ORDER BY id DESC", (filial, like))
    lines = [f"{fmt_dt(r['dt'])} — {r['book_name']} / {r['level_name']}, {r['qty']} ta, {fmt_money(r['total'])}"
             f"{' (bekor qilish)' if r['kind'] == 'cancel' else (' (tuzatildi)' if r['kind'] == 'fix' else '')}"
             f" — {r['user_name'] or ''}" for r in data[:30]]
    tq, ts = sum(int(r["qty"]) for r in data), sum(_num(r["total"]) for r in data)
    wb = Workbook()
    wb.remove(wb.active)
    add_sheet(wb, "Sotuvlar", ["ID", "Sana", "Kitob", "Daraja", "Turi", "Soni", "Narx", "Summa", "Kim sotdi"],
              [[r["id"], r["dt"], r["book_name"], r["level_name"], {"cancel": "bekor qilish", "fix": "tuzatish"}.get(r["kind"], "sotuv"),
                int(r["qty"]), _num(r["price"]), _num(r["total"]), r["user_name"] or ""] for r in data],
              money_cols=(7, 8), total_cols=(6, 8))
    add_inventory_sheet(wb, filial)
    add_journal_sheet(wb, prefix, filial)
    buf = io.BytesIO()
    wb.save(buf)
    caption = (f"🧾 {filial} — sotuvlar ({HIST_PERIODS[code]})\nJami: {tq} ta, {fmt_money(ts)}\n\n" +
               ("\n".join(lines) if lines else "Sotuv yo'q"))[:1000]
    await c.message.answer_document(BufferedInputFile(buf.getvalue(), filename=f"sotuvlar_{prefix or 'hammasi'}.xlsx"),
                                    caption=caption, reply_markup=filial_kb())


# =====================================================================
# NAZORATCHI bo'limi
# =====================================================================
@ctrl_r.message(F.text == BTN_BACK)
async def c_back(m: Message, state: FSMContext):
    await fresh(state)
    await m.answer("Nazoratchi menyusi:", reply_markup=ctrl_kb())


# ---------- Kitoblarni boshqarish ----------
BOOK_ACTIONS = {
    BTN_LEVEL_CREATE: ("level_create", "Qaysi kitobga daraja yaratmoqchisiz?"),
    BTN_PRICE: ("price", "Qaysi kitobga narx qo'yasiz?"),
    BTN_STOCK_ADD: ("stock_book", "Qaysi kitob omborga qo'shiladi?"),
    BTN_BOOK_EDIT: ("book_rename", "Qaysi kitob nomini o'zgartirasiz?"),
    BTN_BOOK_DELETE: ("book_delete", "Qaysi kitobni arxivga olasiz?"),
    BTN_LEVEL_EDIT: ("level_rename", "Qaysi kitob darajasini o'zgartirasiz?"),
    BTN_LEVEL_DELETE: ("level_delete", "Qaysi kitob darajasini arxivga olasiz?"),
}


@ctrl_r.message(F.text == BTN_C_BOOKS)
async def c_books(m: Message, state: FSMContext):
    await fresh(state)
    await m.answer("📚 Kitoblar bo'limi:", reply_markup=book_kb())


@ctrl_r.message(F.text == BTN_BOOK_CREATE)
async def c_book_create(m: Message, state: FSMContext):
    await fresh(state, action="book_create")
    await state.set_state(Form.text)
    await m.answer("Kitob nomini yozing:")


@ctrl_r.message(F.text.in_(set(BOOK_ACTIONS)))
async def c_book_action(m: Message, state: FSMContext):
    action, question = BOOK_ACTIONS[m.text]
    await fresh(state, action=action)
    markup = book_buttons()
    await m.answer(question if markup else "Avval kitob yarating.", reply_markup=markup or book_kb())


@ctrl_r.message(F.text == BTN_STOCK_VIEW)
async def c_stock_view(m: Message, state: FSMContext):
    await fresh(state)
    await send_long(m, stock_overview_text(), reply_markup=book_kb())


@ctrl_r.callback_query(F.data == "nav:books")
async def c_nav_books(c: CallbackQuery, state: FSMContext):
    await fresh(state)
    await c.message.answer("📚 Kitoblar bo'limi:", reply_markup=book_kb())


@ctrl_r.callback_query(F.data.startswith("book:"))
async def c_book_picked(c: CallbackQuery, state: FSMContext):
    action = (await state.get_data()).get("action")
    book_id = int(c.data.split(":")[1])
    book = one("SELECT id, name FROM books WHERE id=?", (book_id,))
    if not book or action not in set(a for a, _ in BOOK_ACTIONS.values()):
        await fresh(state)
        await c.message.answer("Bu tugma eskirgan. Menyudan qaytadan tanlang.", reply_markup=book_kb())
        return
    await state.update_data(book_id=book_id)
    if action == "level_create":
        await state.set_state(Form.text)
        await safe_edit(c, f"📚 {book['name']}\nDaraja nomini yozing:")
    elif action == "book_rename":
        await state.set_state(Form.text)
        await safe_edit(c, f"📚 {book['name']}\nYangi kitob nomini yozing:")
    elif action == "book_delete":
        in_filials = val("SELECT COALESCE(SUM(fs.qty),0) AS v FROM filial_stock fs JOIN levels l ON l.id=fs.level_id "
                         "WHERE l.book_id=?", (book_id,))
        if int(in_filials or 0) > 0:
            await safe_edit(c, f"❌ «{book['name']}» kitobidan filiallarda {in_filials} ta bor. Avval ularni qaytarib oling.")
            return
        await safe_edit(c, f"❗ «{book['name']}» kitobi arxivga olinadi: ro'yxatlarda ko'rinmaydi, lekin butun tarix "
                           "(berilgan, sotilgan, qarz) saqlanadi. Keyin «♻️ Arxivdan qaytarish» bilan qaytarish mumkin. "
                           "Davom etasizmi?",
                        reply_markup=kb([("🗄 Ha, arxivga olish", f"delbook:{book_id}"), ("❌ Yo'q", "nav:books")], 2))
    else:
        markup = level_buttons(book_id)
        await c.message.answer("Qaysi daraja?" if markup else "Bu kitobda daraja yo'q.", reply_markup=markup or book_kb())


@ctrl_r.callback_query(F.data.startswith("wizgive:"))
async def c_wiz_give(c: CallbackQuery, state: FSMContext):
    lid = int(c.data.split(":")[1])
    with tx() as t:
        lev, cq = level_info(t, lid), central_qty(t, lid)
    if not lev or cq <= 0:
        await c.message.answer("❌ Omborda bu kitob yo'q. Avval omborga qo'shing.", reply_markup=book_kb())
        return
    await fresh(state, action="give", pre_level=lid)
    await c.message.answer(f"🚚 {lev['book_name']} / {lev['name']} — omborda {cq} ta.\nQaysi filialga sotiladi?",
                           reply_markup=filials_kb())


@ctrl_r.callback_query(F.data.startswith("wizprice:"))
async def c_wiz_price(c: CallbackQuery, state: FSMContext):
    with tx() as t:
        lev = level_info(t, int(c.data.split(":")[1]))
    if not lev:
        await c.message.answer("Kitob darajasi topilmadi.", reply_markup=book_kb())
        return
    await fresh(state, action="wiz_price", book_id=lev["book_id"], level_id=lev["id"])
    await state.set_state(Form.price_buy)
    await safe_edit(c, f"💰 {lev['book_name']} / {lev['name']}\nQanchaga xarid qildingiz (olish narxi)?")


@ctrl_r.callback_query(F.data.startswith("wizlevel:"))
async def c_wiz_level(c: CallbackQuery, state: FSMContext):
    book = one("SELECT id, name FROM books WHERE id=?", (int(c.data.split(":")[1]),))
    if not book:
        await c.message.answer("Kitob topilmadi.", reply_markup=book_kb())
        return
    await fresh(state, action="level_create_wiz", book_id=book["id"])
    await state.set_state(Form.text)
    await c.message.answer(f"📚 {book['name']}\nYangi daraja nomini yozing:")


@ctrl_r.callback_query(F.data.startswith("delbook:"))
async def c_book_delete(c: CallbackQuery, state: FSMContext):
    book_id = int(c.data.split(":")[1])
    execute("UPDATE books SET archived=1 WHERE id=?", (book_id,))
    await fresh(state)
    await safe_edit(c, "✅ Kitob arxivga olindi. Tarixi saqlandi.")
    await c.message.answer("📚 Kitoblar bo'limi:", reply_markup=book_kb())


@ctrl_r.callback_query(F.data.startswith("level:"))
async def c_level_picked(c: CallbackQuery, state: FSMContext):
    action = (await state.get_data()).get("action")
    lid = int(c.data.split(":")[1])
    with tx() as t:
        lev, cq = level_info(t, lid), central_qty(t, lid)
        fq = int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_stock WHERE level_id=?", (lid,)) or 0)
    if not lev or action not in ("price", "stock_book", "level_rename", "level_delete"):
        await fresh(state)
        await c.message.answer("Bu tugma eskirgan. Menyudan qaytadan tanlang.", reply_markup=book_kb())
        return
    await state.update_data(level_id=lid)
    title = f"📚 {lev['book_name']} / {lev['name']}"
    if action == "price":
        await state.set_state(Form.price_buy)
        hist = price_history_text(lid, 3)
        await safe_edit(c, f"{title}\nHozirgi narx: olish {fmt_money(lev['buy_price'])}, sotish {fmt_money(lev['sell_price'])}\n"
                           + (f"\nOxirgi o'zgarishlar:\n{hist}\n" if hist else "") +
                           "\nYangi narx faqat bundan keyingi berishlarga qo'llanadi, oldingi qarzlar o'zgarmaydi.\n"
                           "Qanchaga xarid qildingiz (olish narxi)?")
    elif action == "stock_book":
        await state.set_state(Form.qty)
        await safe_edit(c, f"{title}\nOmborda: {cq} ta. Nechta qo'shish kerak?")
    elif action == "level_rename":
        await state.set_state(Form.text)
        await safe_edit(c, f"{title}\nYangi daraja nomini yozing:")
    elif action == "level_delete":
        if fq > 0:
            await safe_edit(c, f"❌ {title} filiallarda {fq} ta bor. Avval ularni qaytarib oling.")
            return
        await safe_edit(c, f"❗ {title} darajasi arxivga olinadi (omborda {cq} ta bor — u ham arxivda saqlanadi). "
                           "Tarix o'chmaydi. Davom etasizmi?",
                        reply_markup=kb([("🗄 Ha, arxivga olish", f"dellevel:{lid}"), ("❌ Yo'q", "nav:books")], 2))


@ctrl_r.callback_query(F.data.startswith("dellevel:"))
async def c_level_delete(c: CallbackQuery, state: FSMContext):
    lid = int(c.data.split(":")[1])
    execute("UPDATE levels SET archived=1 WHERE id=?", (lid,))
    await fresh(state)
    await safe_edit(c, "✅ Daraja arxivga olindi. Tarixi saqlandi.")
    await c.message.answer("📚 Kitoblar bo'limi:", reply_markup=book_kb())


@ctrl_r.message(F.text == BTN_ARCHIVE)
async def c_archive(m: Message, state: FSMContext):
    await fresh(state)
    bs = rows("SELECT id, name FROM books WHERE COALESCE(archived,0)=1 ORDER BY name")
    ls = rows("SELECT l.id, b.name AS book, l.name AS level FROM levels l JOIN books b ON b.id=l.book_id "
              "WHERE COALESCE(l.archived,0)=1 AND COALESCE(b.archived,0)=0 ORDER BY b.name, l.name")
    if not bs and not ls:
        await m.answer("🗄 Arxiv bo'sh.", reply_markup=book_kb())
        return
    await m.answer("🗄 Arxiv. Qaytarish uchun tanlang:",
                   reply_markup=kb([(f"📚 {b['name']}", f"unarch:b:{b['id']}") for b in bs] +
                                   [(f"🔹 {r['book']} / {r['level']}", f"unarch:l:{r['id']}") for r in ls]))


@ctrl_r.callback_query(F.data.startswith("unarch:"))
async def c_unarchive(c: CallbackQuery):
    _, kind, oid = c.data.split(":")
    execute(f"UPDATE {'books' if kind == 'b' else 'levels'} SET archived=0 WHERE id=?", (int(oid),))
    await safe_edit(c, "✅ Arxivdan qaytarildi.")


def price_history_text(level_id=None, limit=30) -> str:
    q = "SELECT * FROM price_history" + (" WHERE level_id=?" if level_id else "") + f" ORDER BY id DESC LIMIT {int(limit)}"
    data = rows(q, (level_id,) if level_id else ())
    return "\n".join(f"{fmt_dt(r['dt'])} — {'' if level_id else r['book_name'] + ' / ' + r['level_name'] + ': '}"
                     f"sotish {fmt_money(r['old_sell'])} → {fmt_money(r['new_sell'])}, "
                     f"olish {fmt_money(r['old_buy'])} → {fmt_money(r['new_buy'])} ({r['user_name'] or '-'})" for r in data)


@ctrl_r.message(F.text == BTN_PRICE_HIST)
async def c_price_hist(m: Message, state: FSMContext):
    await fresh(state)
    await send_long(m, "🧾 Narx tarixi (oxirgi 30 ta o'zgarish):\n\n" + (price_history_text() or "Hali o'zgarish yo'q"),
                    reply_markup=book_kb())


# ---------- Filialga berish / qaytarish / pul ----------
@ctrl_r.message(F.text.in_({BTN_C_GIVE, BTN_C_RETURN}))
async def c_pick_filial(m: Message, state: FSMContext):
    action = {BTN_C_GIVE: "give", BTN_C_RETURN: "return"}[m.text]
    await fresh(state, action=action)
    await m.answer(f"{m.text}\nQaysi filial?", reply_markup=filials_kb())


@ctrl_r.message(IsFilial())
async def c_filial_picked(m: Message, state: FSMContext):
    st = await state.get_state()
    if st == AdminForm.fname.state:  # v14: yangi filial nomi mavjud nom bilan bir xil yozilgan
        return await a_filial_name(m, state)
    if st == AdminForm.flogin.state:
        return await a_filial_login(m, state)
    d = await state.get_data()
    action, f = d.get("action"), m.text
    if action == "give":
        pre = d.get("pre_level")
        if pre:  # kitob yaratilgandan keyin to'g'ridan-to'g'ri sotish
            with tx() as t:
                lev, cq = level_info(t, pre), central_qty(t, pre)
            if not lev or cq <= 0 or _num(lev["sell_price"]) <= 0:
                await fresh(state)
                await m.answer("❌ Bu kitob omborda yo'q yoki narxi qo'yilmagan.", reply_markup=ctrl_kb())
                return
            await state.update_data(filial=f, level_id=pre)
            await state.set_state(Form.qty)
            await m.answer(f"📚 {lev['book_name']} / {lev['name']} → {f}\nNarxi: {fmt_money(lev['sell_price'])}. "
                           f"Omborda {cq} ta.\nNechta beriladi?")
            return
        markup = central_level_buttons("give")
        if not markup:
            await fresh(state)
            await m.answer("❌ Omborda kitob yo'q. Avval «📚 Kitoblar → 📥 Omborga kitob qo'shish».", reply_markup=ctrl_kb())
            return
        await state.update_data(filial=f)
        await m.answer(f"🚚 {f} filialiga qaysi kitob beriladi?", reply_markup=markup)
    elif action == "return":
        markup = filial_level_buttons(f, "ret")
        if not markup:
            await m.answer(f"{f} filialida kitob yo'q. Boshqa filialni tanlang.", reply_markup=filials_kb())
            return
        await state.update_data(filial=f)
        await m.answer(f"↩️ {f} filialidan qaysi kitob qaytariladi?", reply_markup=markup)
    elif action == "detail":
        await send_long(m, filial_detail_text(f), reply_markup=filials_kb())
    elif action == "akt":
        await m.answer(f"📑 {f} — qaysi davr uchun?", reply_markup=akt_period_kb(f))
    else:
        await m.answer("Avval menyudan amalni tanlang.", reply_markup=ctrl_kb())


@ctrl_r.callback_query(F.data.startswith(("give:", "ret:")))
async def c_give_level(c: CallbackQuery, state: FSMContext):
    kind, lid = c.data.split(":")
    lid = int(lid)
    d = await state.get_data()
    f, action = d.get("filial"), d.get("action")
    if not f or action != ("give" if kind == "give" else "return"):
        await fresh(state)
        await c.message.answer("Bu tugma eskirgan. Menyudan qaytadan tanlang.", reply_markup=ctrl_kb())
        return
    with tx() as t:
        lev = level_info(t, lid)
        cq, fq, lots = central_qty(t, lid), filial_qty(t, f, lid), lots_text(t, f, lid)
    if not lev:
        await c.message.answer("Kitob topilmadi.", reply_markup=ctrl_kb())
        return
    title = f"📚 {lev['book_name']} / {lev['name']}"
    if kind == "give":
        if _num(lev["sell_price"]) <= 0:
            await fresh(state)
            await c.message.answer(f"❌ {title} uchun sotish narxi qo'yilmagan. Avval «📚 Kitoblar → 💰 Narx qo'yish».",
                                   reply_markup=ctrl_kb())
            return
        await state.update_data(level_id=lid)
        await state.set_state(Form.qty)
        await safe_edit(c, f"{title} → {f}\nNarxi: {fmt_money(lev['sell_price'])}. Omborda {cq} ta.\nNechta beriladi?")
    else:
        await state.update_data(level_id=lid)
        await state.set_state(Form.qty)
        await safe_edit(c, f"{title} ← {f}\nFilialda {fq} ta: {lots or '-'}.\n"
                           "Qaytarilganda eng eski partiyadan, o'sha berilgan narxida qarzdan ayriladi.\nNechta qaytariladi?")


# ---------- 💳 Qarzni to'lash ----------
def debtors_list():
    """[(indeks, filial, qarz)] — faqat qarzi bor filiallar, katta qarz birinchi."""
    with tx() as t:
        data = [(FILIAL_IDS.get(f), f, filial_debt(t, f)) for f in FILIALS]
    return sorted((x for x in data if x[2] > 0), key=lambda x: -x[2])


@ctrl_r.message(F.text.in_({BTN_C_PAY, OLD_BTN_C_PAY}))
async def c_debt_pay(m: Message, state: FSMContext):
    await fresh(state)
    debtors = debtors_list()
    if not debtors:
        await m.answer("💳 Qarzi bor filial yo'q. ✅", reply_markup=ctrl_kb())
        return
    total = sum(d for _, _, d in debtors)
    await m.answer(f"💳 Qarzni to'lash\nJami qarz: {fmt_money(total)}\n\nQaysi filial to'layapti?",
                   reply_markup=kb([(f"{f} — {fmt_money(d)}", f"pd:{i}") for i, f, d in debtors]
                                   + [("❌ Bekor qilish", "pdx")]))


@ctrl_r.callback_query(F.data.startswith("pd:"))
async def c_debt_pick(c: CallbackQuery, state: FSMContext):
    f = filial_by_id(c.data.split(":")[1])
    if not f:
        await c.message.answer("Bu tugma eskirgan. Menyudan qaytadan tanlang.", reply_markup=ctrl_kb())
        return
    with tx() as t:
        s = filial_summary(t, f)
        pays = payments_lines(t, "", f, limit=5)
    if s["debt"] <= 0:
        await fresh(state)
        await safe_edit(c, f"✅ {f} filialining qarzi yo'q ({debt_label(s['debt'])}).")
        return
    await fresh(state, action="debtpay", filial=f)
    await state.set_state(Form.money)
    text = (f"💳 {f}\n\n"
            f"📥 Olgan kitoblari: {fmt_money(s['given_sum'])}\n"
            f"✅ Oldin to'lagan: {fmt_money(s['paid'])}\n"
            f"💳 Hozirgi qarzi: {fmt_money(s['debt'])}\n")
    if pays:
        text += "\nOxirgi to'lovlar:\n" + "\n".join(pays) + "\n"
    text += "\nQancha to'lanyapti? Summani yozing (masalan: 200000 yoki 200 000)."
    await safe_edit(c, text, reply_markup=kb([(f"✅ To'liq to'lash — {fmt_money(s['debt'])}", "pdfull"),
                                              ("❌ Bekor qilish", "pdx")]))


@ctrl_r.callback_query(F.data == "pdx")
async def c_debt_cancel(c: CallbackQuery, state: FSMContext):
    await fresh(state)
    await safe_edit(c, "Qarz to'lash bekor qilindi.")
    await c.message.answer("Nazoratchi menyusi:", reply_markup=ctrl_kb())


async def save_debt_payment(msg: Message, state: FSMContext, bot: Bot, amount: Optional[float], uid: int, uname: str):
    """Qarz to'lovini saqlaydi. amount=None — qarzning hammasi to'lanadi."""
    d = await state.get_data()
    f = d.get("filial")
    if d.get("action") != "debtpay" or f not in FILIALS:
        await fresh(state)
        await msg.answer("Amal eskirgan. «💳 Qarzni to'lash» ni qaytadan bosing.", reply_markup=ctrl_kb())
        return
    try:
        with tx() as t:
            debt = filial_debt(t, f)
            if debt <= 0:
                raise UserError(f"✅ {f} filialining qarzi qolmagan.")
            if amount is None:
                amount = debt
            if amount > debt:
                raise UserError(f"❌ Summa qarzdan katta! {f} qarzi: {fmt_money(debt)}.\n"
                                f"{fmt_money(debt)} dan oshmaydigan summa yozing.", retry=True)
            after = round(debt - amount, 2)
            t.run("INSERT INTO filial_payments(dt,filial,amount,debt_after,kind,user_id,user_name) VALUES(?,?,?,?,?,?,?)",
                  (now(), f, amount, after, "debt", uid, uname))
    except UserError as e:
        if e.retry:
            await msg.answer(e.text)
            return
        await fresh(state)
        await msg.answer(e.text, reply_markup=ctrl_kb())
        return
    await fresh(state)
    when = now_dt().strftime("%d.%m.%Y %H:%M")
    closed = "\n🎉 Qarz to'liq yopildi!" if after <= 0 else ""
    sent = await notify_filial(bot, f, f"✅ {fmt_money(amount)} qarzingiz to'landi.\n"
                                       f"💳 Qolgan qarz: {fmt_money(after)}\n📅 Sana: {when}{closed}")
    await notify_role(bot, ROLE_BOSS, f"💳 Qarz to'lovi: {f}\n✅ To'landi: {fmt_money(amount)}\n"
                                      f"💳 Qolgan qarz: {fmt_money(after)}\n📅 {when}\n👮 Kiritdi: {uname}")
    delivered = ("📨 Filialga Telegram xabar yuborildi." if sent else
                 "⚠️ Filialdan botga kirgan xodim yo'q — Telegram xabar yetkazilmadi (to'lov baribir saqlandi).")
    # v10: SMS yuborilmaydi — xabarlar faqat Telegram bot orqali
    log.info("Qarz to'lovi: %s %s so'm, qolgan %s (user_id=%s)", f, amount, after, uid)
    await msg.answer(f"✅ {f}: {fmt_money(amount)} qarz to'landi.\n"
                     f"💳 Qolgan qarz: {fmt_money(after)}\n📅 Sana: {when}{closed}\n{delivered}\n\n"
                     f"Xato kiritgan bo'lsangiz: «{BTN_C_UNDO}».", reply_markup=ctrl_kb())


async def ask_pay_confirm(msg: Message, state: FSMContext, amount: Optional[float]):
    """TTZ 3.6: to'lov saqlanishidan oldin tasdiqlanadi."""
    d = await state.get_data()
    f = d.get("filial")
    with tx() as t:
        debt = filial_debt(t, f) if f in FILIALS else 0
    if d.get("action") != "debtpay" or debt <= 0:
        await fresh(state)
        await msg.answer("Amal eskirgan. «💳 Qarzni to'lash» ni qaytadan bosing.", reply_markup=ctrl_kb())
        return
    amt = debt if amount is None else amount
    if amt > debt:
        await msg.answer(f"❌ Summa qarzdan katta! {f} qarzi: {fmt_money(debt)}.\n"
                         f"{fmt_money(debt)} dan oshmaydigan summa yozing.")
        return
    await state.update_data(pending_amount=amt)
    await msg.answer(f"Tasdiqlaysizmi?\n\n🏢 {f}\n💳 Hozirgi qarz: {fmt_money(debt)}\n✅ To'lov: {fmt_money(amt)}\n"
                     f"💳 To'lovdan keyin qoladi: {fmt_money(debt - amt)}",
                     reply_markup=kb([("✅ Tasdiqlash", "pdok"), ("❌ Bekor qilish", "pdx")], 2))


@ctrl_r.callback_query(F.data == "pdfull")
async def c_debt_full(c: CallbackQuery, state: FSMContext):
    try:
        await c.message.edit_reply_markup(reply_markup=None)  # ikki marta bosilmasin
    except Exception:
        pass
    await ask_pay_confirm(c.message, state, None)


@ctrl_r.callback_query(F.data == "pdok")
async def c_debt_ok(c: CallbackQuery, state: FSMContext, bot: Bot):
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    amount = (await state.get_data()).get("pending_amount")
    if not amount:
        await fresh(state)
        await c.message.answer("Bu tugma eskirgan. «💳 Qarzni to'lash» ni qaytadan bosing.", reply_markup=ctrl_kb())
        return
    await save_debt_payment(c.message, state, bot, _num(amount), c.from_user.id, user_name(c))


@ctrl_r.message(Form.money, NOT_MENU)
async def c_money(m: Message, state: FSMContext):
    try:
        amount = parse_money(m.text)
    except ValueError:
        await m.answer("❌ Faqat raqam bilan summa yozing (masalan: 200000 yoki 200 000).")
        return
    if amount <= 0:
        await m.answer("❌ Summa 0 dan katta bo'lishi kerak.")
        return
    if amount > MAX_MONEY:
        await m.answer("❌ Summa juda katta. Qaytadan tekshirib yozing.")
        return
    await ask_pay_confirm(m, state, amount)


# ---------- Matn, narx va son kiritish ----------
@ctrl_r.message(Form.text, NOT_MENU)
async def c_text_input(m: Message, state: FSMContext):
    d = await state.get_data()
    action = d.get("action")
    text = (m.text or "").strip()
    if not text or len(text) > 100:
        await m.answer("Iltimos, 1–100 belgidan iborat nom yozing.")
        return
    try:
        if action == "book_create":
            with tx() as t:
                t.run("INSERT INTO books(name) VALUES(?)", (text,))
                bid = t.val("SELECT id AS v FROM books WHERE name=?", (text,))
            await fresh(state, action="level_create_wiz", book_id=bid)
            await state.set_state(Form.text)
            await m.answer(f"✅ Kitob yaratildi: {text}\n\nEndi shu kitobning daraja nomini yozing (masalan: Beginner):")
            return
        elif action in ("level_create", "level_create_wiz"):
            with tx() as t:
                t.run("INSERT INTO levels(book_id,name) VALUES(?,?)", (d["book_id"], text))
                lid = t.val("SELECT id AS v FROM levels WHERE book_id=? AND name=?", (d["book_id"], text))
            await fresh(state)
            await m.answer(f"✅ Daraja yaratildi: {text}\n\nNarx kitob yaratishda emas, alohida narx bo'limida qo'yiladi. "
                           "Hozir narx qo'yasizmi?",
                           reply_markup=kb([("💰 Narx qo'yish", f"wizprice:{lid}"),
                                            ("➕ Yana daraja qo'shish", f"wizlevel:{d['book_id']}"), ("✅ Tayyor", "nav:books")]))
            return
        elif action == "book_rename":
            execute("UPDATE books SET name=? WHERE id=?", (text, d["book_id"]))
            msg, markup = "✅ Kitob nomi o'zgartirildi.", book_kb()
        elif action == "level_rename":
            execute("UPDATE levels SET name=? WHERE id=?", (text, d["level_id"]))
            msg, markup = "✅ Daraja nomi o'zgartirildi.", book_kb()
        else:
            msg, markup = "Amal eskirgan. Menyudan qaytadan tanlang.", ctrl_kb()
    except INTEGRITY_ERRORS:
        await m.answer("❌ Bu nom oldin yaratilgan (arxivda bo'lishi mumkin — «♻️ Arxivdan qaytarish»). Boshqa nom yozing.")
        return
    await fresh(state)
    await m.answer(msg, reply_markup=markup)


@ctrl_r.message(Form.price_buy, NOT_MENU)
async def c_price_buy(m: Message, state: FSMContext):
    try:
        v = parse_money(m.text)
    except ValueError:
        await m.answer("Faqat summa yozing (masalan: 25000).")
        return
    await state.update_data(buy_price=v)
    await state.set_state(Form.price_sell)
    await m.answer("Filialga qanchadan beriladi (sotish narxi)?")


@ctrl_r.message(Form.price_sell, NOT_MENU)
async def c_price_sell(m: Message, state: FSMContext):
    try:
        v = parse_money(m.text)
    except ValueError:
        await m.answer("Faqat summa yozing (masalan: 35000).")
        return
    if v <= 0:
        await m.answer("Sotish narxi 0 dan katta bo'lishi kerak.")
        return
    d = await state.get_data()
    with tx() as t:
        lev = level_info(t, d["level_id"])
        if not lev:
            await fresh(state)
            await m.answer("Kitob darajasi topilmadi.", reply_markup=book_kb())
            return
        t.run("UPDATE levels SET buy_price=?, sell_price=? WHERE id=?", (d["buy_price"], v, d["level_id"]))
        if _num(lev["buy_price"]) != d["buy_price"] or _num(lev["sell_price"]) != v:
            t.run("INSERT INTO price_history(dt,level_id,book_name,level_name,old_buy,old_sell,new_buy,new_sell,user_id,user_name) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?)", (now(), lev["id"], lev["book_name"], lev["name"], _num(lev["buy_price"]),
                                                 _num(lev["sell_price"]), d["buy_price"], v, m.from_user.id, user_name(m)))
    warn = "\n⚠️ Sotish narxi olish narxidan past!" if v < d["buy_price"] else ""
    if d.get("action") == "wiz_price":
        await fresh(state, action="wiz_stock", book_id=d.get("book_id"), level_id=d["level_id"])
        await state.set_state(Form.qty)
        await m.answer(f"✅ Narx saqlandi: olish {fmt_money(d['buy_price'])}, sotish {fmt_money(v)}{warn}\n\n"
                       "📥 Omborga nechta kitob qo'shamiz? (hozircha qo'shmasangiz 0 yozing)")
        return
    await fresh(state)
    await m.answer(f"✅ Narx saqlandi: olish {fmt_money(d['buy_price'])}, sotish {fmt_money(v)}{warn}\n"
                   "Yangi narx bundan keyingi berishlarga qo'llanadi.", reply_markup=book_kb())


@ctrl_r.message(Form.qty, NOT_MENU)
async def c_qty(m: Message, state: FSMContext, bot: Bot):
    d = await state.get_data()
    qty = parse_qty(m.text)
    if qty is None and d.get("action") == "wiz_stock" and (m.text or "").strip() == "0":
        qty = 0
    if qty is None:
        await m.answer("Faqat 0 dan katta butun son yozing.")
        return
    if d.get("action") == "give" and not d.get("confirmed"):  # TTZ 3.4: operatsiya tasdiqlanadi
        with tx() as t:
            lev, cq = level_info(t, d.get("level_id")), central_qty(t, d.get("level_id"))
        if not lev or not d.get("filial"):
            await fresh(state)
            await m.answer("❌ Kitob yoki filial topilmadi.", reply_markup=ctrl_kb())
            return
        if qty > cq:
            await m.answer(f"❌ Omborda yetarli emas. Qolgan: {cq} ta. Boshqa son yozing.")
            return
        price = _num(lev["sell_price"])
        await state.update_data(pending_qty=qty)
        await m.answer(f"Tasdiqlaysizmi?\n\n🏢 Filial: {d['filial']}\n📚 {lev['book_name']} / {lev['name']}\n"
                       f"🔢 Soni: {qty} ta × {fmt_money(price)} = {fmt_money(price * qty)}\n"
                       f"💳 Filial qarziga {fmt_money(price * qty)} qo'shiladi.",
                       reply_markup=kb([("✅ Tasdiqlash", "giveok"), ("❌ Bekor qilish", "givex")], 2))
        return
    await process_qty(m, state, bot, d, qty, m.from_user.id, user_name(m))


@ctrl_r.callback_query(F.data.in_({"giveok", "givex"}))
async def c_give_confirm(c: CallbackQuery, state: FSMContext, bot: Bot):
    d = await state.get_data()
    try:
        await c.message.edit_reply_markup(reply_markup=None)  # ikki marta bosilmasin
    except Exception:
        pass
    if c.data == "givex" or d.get("action") != "give" or not d.get("pending_qty"):
        await fresh(state)
        await c.message.answer("Bekor qilindi." if c.data == "givex" else "Bu tugma eskirgan.", reply_markup=ctrl_kb())
        return
    d["confirmed"] = True
    await process_qty(c.message, state, bot, d, int(d["pending_qty"]), c.from_user.id, user_name(c))


async def process_qty(m: Message, state: FSMContext, bot: Bot, d: dict, qty: int, uid: int, uname: str):
    action, f = d.get("action"), d.get("filial")
    note = None
    try:
        with tx() as t:
            if action == "stock_book":
                if not level_info(t, d["level_id"]):
                    raise UserError("❌ Kitob darajasi topilmadi.")
                add_central(t, d["level_id"], qty)
                log_stock_in(t, d["level_id"], qty, uid, uname)
                msg = f"✅ Omborga qo'shildi: {qty} ta.\n📦 Hozir omborda: {central_qty(t, d['level_id'])} ta."
                markup = book_kb()
            elif action == "wiz_stock":
                lev = level_info(t, d["level_id"])
                if not lev:
                    raise UserError("❌ Kitob darajasi topilmadi.")
                if qty > 0:
                    add_central(t, d["level_id"], qty)
                    log_stock_in(t, d["level_id"], qty, uid, uname)
                cq = central_qty(t, d["level_id"])
                msg = (f"✅ Tayyor!\n📚 {lev['book_name']} / {lev['name']}\n"
                       f"💰 Olish: {fmt_money(lev['buy_price'])} | Sotish: {fmt_money(lev['sell_price'])}\n"
                       f"📦 Omborda: {cq} ta")
                btns = []
                if cq > 0:
                    btns.append(("🚚 Shu kitobni filialga sotish", f"wizgive:{d['level_id']}"))
                btns += [("➕ Yana daraja qo'shish", f"wizlevel:{lev['book_id']}"), ("✅ Tayyor", "nav:books")]
                markup = kb(btns)
            elif action in ("give", "return"):
                lid = d["level_id"]
                lev = level_info(t, lid)
                if not lev or not f:
                    raise UserError("❌ Kitob yoki filial topilmadi.")
                name = f"{lev['book_name']} / {lev['name']}"
                if action == "give":
                    take_central(t, lid, qty)
                    add_filial(t, f, lid, qty)
                    price = _num(lev["sell_price"])
                    lot_id = lot_add(t, f, lid, qty, price)
                    t.run("INSERT INTO book_gives(dt,filial,level_id,book_name,level_name,qty,price,total,kind,user_id,"
                          "user_name,lot_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                          (now(), f, lid, lev["book_name"], lev["name"], qty, price, price * qty, "give", uid, uname, lot_id))
                    debt = filial_debt(t, f)
                    msg = (f"✅ {f} filialiga berildi: {name}, {qty} ta = {fmt_money(price * qty)}\n"
                           f"📦 Omborda qoldi: {central_qty(t, lid)} ta\n💳 Filial qarzi: {debt_label(debt)}")
                    note = f"📥 Sizga kitob berildi: {name}, {qty} ta = {fmt_money(price * qty)}\n💳 Qarzingiz: {debt_label(debt)}"
                else:
                    take_filial(t, f, lid, qty)
                    add_central(t, lid, qty)
                    gid = t.insert("INSERT INTO book_gives(dt,filial,level_id,book_name,level_name,qty,price,total,kind,"
                                   "user_id,user_name) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                   (now(), f, lid, lev["book_name"], lev["name"], -qty, 0, 0, "return", uid, uname))
                    total = lots_take(t, "return", gid, f, lid, qty)
                    price = round(total / qty, 2)
                    t.run("UPDATE book_gives SET price=?, total=? WHERE id=?", (price, -total, gid))
                    debt = filial_debt(t, f)
                    msg = (f"✅ {f} filialidan qaytarildi: {name}, {qty} ta = {fmt_money(total)}\n"
                           f"💳 Filial qarzi: {debt_label(debt)}")
                    note = f"↩️ Sizdan kitob qaytarib olindi: {name}, {qty} ta\n💳 Qarzingiz: {debt_label(debt)}"
                markup = ctrl_kb()
            else:
                raise UserError("Amal eskirgan. Menyudan qaytadan tanlang.")
    except UserError as e:
        if e.retry:
            await m.answer(e.text)
            return
        await fresh(state)
        await m.answer(e.text, reply_markup=ctrl_kb())
        return
    order = None
    if action == "give" and d.get("order_id"):
        with tx() as t:
            order = mark_order_done(t, d["order_id"], qty, uname)
        if order:
            msg += f"\n🛒 Zakas #{order['id']} bajarildi."
            note = (note or "") + f"\n\n✅ Zakasingiz bajarildi:\n{order_line(order, False)}"
    await fresh(state)
    await m.answer(msg, reply_markup=markup)
    if note:
        await notify_filial(bot, f, note)


# ---------- Ko'rish ----------
@ctrl_r.message(F.text == BTN_C_STOCK)
async def c_stock(m: Message, state: FSMContext):
    await fresh(state)
    await send_long(m, central_stock_text(), reply_markup=ctrl_kb())


@ctrl_r.message(F.text == BTN_C_FILIALS)
async def c_filials(m: Message, state: FSMContext):
    await fresh(state, action="detail")
    await send_long(m, filials_status_text() + "\nBatafsil ko'rish uchun filialni tanlang:", reply_markup=filials_kb())


# =====================================================================
# Hisobotlar (nazoratchi va rahbar)
# =====================================================================
async def reports_menu(m: Message, state: FSMContext):
    await fresh(state)
    await m.answer("📊 Qaysi hisobot kerak?", reply_markup=report_kb())


async def report_day(m: Message, role: str):
    await send_report(m, today_prefix(), "kunlik", "✅ Kunlik Excel hisobot.", role_kb(role))


async def report_all(m: Message, role: str):
    await send_report(m, "", "umumiy", "✅ Umumiy Excel hisobot (hamma vaqt).", role_kb(role))


async def report_month_menu(m: Message):
    await m.answer("Qaysi oy?", reply_markup=month_kb())


async def report_month(m: Message, role: str):
    month_num, today = MONTH_LABEL_TO_NUM[m.text], now_dt()
    year = today.year if month_num <= today.month else today.year - 1  # kelajakdagi oy => o'tgan yil
    await send_report(m, f"{year}-{month_num:02d}", f"{year}-{month_num:02d}",
                      f"✅ {year}-yil {m.text.replace('📅 ', '')} oyi Excel hisobot.", role_kb(role))


for _r in (ctrl_r, boss_r):
    _r.message.register(reports_menu, F.text == BTN_REPORTS)
    _r.message.register(report_day, F.text == BTN_XLS_DAY)
    _r.message.register(report_all, F.text == BTN_XLS_ALL)
    _r.message.register(report_month_menu, F.text == BTN_XLS_MONTH)
    _r.message.register(report_month, F.text.in_(set(MONTH_LABEL_TO_NUM)))


# =====================================================================
# RAHBAR bo'limi
# =====================================================================
@boss_r.message(F.text == BTN_BACK)
async def b_back(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Rahbar menyusi:", reply_markup=boss_kb())


@boss_r.message(F.text == BTN_B_TODAY)
async def b_today(m: Message, state: FSMContext):
    await state.clear()
    await send_long(m, boss_today_text(), reply_markup=boss_kb())


@boss_r.message(F.text == BTN_B_DEBTORS)
async def b_debtors(m: Message, state: FSMContext):
    await state.clear()
    await send_long(m, debtors_text(), reply_markup=boss_kb())


@boss_r.message(F.text == BTN_B_STOCK)
async def b_stock(m: Message, state: FSMContext):
    await state.clear()
    await send_long(m, stock_overview_text(), reply_markup=boss_kb())


@boss_r.message(F.text == BTN_B_TOTAL)
async def b_total(m: Message, state: FSMContext):
    await state.clear()
    await send_long(m, overall_text(), reply_markup=boss_kb())


@boss_r.message(F.text == BTN_B_FILIAL)
async def b_filial(m: Message, state: FSMContext):
    await state.clear()
    await state.update_data(action="detail")
    await m.answer("Qaysi filial?", reply_markup=filials_kb())


@boss_r.message(F.text == BTN_B_LOGINS)
async def b_logins(m: Message, state: FSMContext):
    await state.clear()
    accs = {r["filial"]: r["login"] for r in rows("SELECT filial, login FROM filial_accounts")}
    lines = [f"• {f}: {('login «' + accs[f] + '»') if f in accs else '❌ kiritilmagan'}" for f in FILIALS]
    await state.update_data(action="setlogin")
    await m.answer("🔑 Filial loginlari:\n\n" + "\n".join(lines) +
                   "\n\nLogin/parolni kiritish yoki o'zgartirish uchun filialni tanlang:", reply_markup=filials_kb())
    await m.answer(f"👁 Parolni ko'rish (xabar {SECRET_TTL} soniyadan keyin o'chadi):", reply_markup=logins_list_markup())


@boss_r.message(IsFilial())
async def b_filial_picked(m: Message, state: FSMContext):
    action = (await state.get_data()).get("action")
    if action == "setlogin":
        await state.update_data(filial=m.text)
        await state.set_state(BossForm.login)
        await m.answer(f"🔑 {m.text}\nYangi login yozing (masalan: olmazor):")
    elif action == "akt":
        await m.answer(f"📑 {m.text} — qaysi davr uchun?", reply_markup=akt_period_kb(m.text))
    else:
        await send_long(m, filial_detail_text(m.text), reply_markup=filials_kb())


@boss_r.message(BossForm.login, NOT_MENU)
async def b_set_login(m: Message, state: FSMContext):
    login = (m.text or "").strip()
    if not (3 <= len(login) <= 50) or " " in login:
        await m.answer("Login 3–50 belgi bo'lsin va bo'sh joy bo'lmasin.")
        return
    f = (await state.get_data()).get("filial")
    other = one("SELECT filial FROM filial_accounts WHERE login=? AND filial<>?", (login, f))
    if other:
        await m.answer(f"❌ Bu login «{other['filial']}» filialiga berilgan. Boshqa login yozing.")
        return
    await state.update_data(login=login)
    await state.set_state(BossForm.password)
    await m.answer(f"Endi parol yozing (kamida {MIN_PASSWORD_LEN} belgi). Xabaringiz chatdan o'chiriladi:")


@boss_r.message(BossForm.password, NOT_MENU)
async def b_set_password(m: Message, state: FSMContext):
    pwd = (m.text or "").strip()
    try:
        await m.delete()
    except Exception:
        pass
    if len(pwd) < MIN_PASSWORD_LEN:
        await m.answer(f"Parol kamida {MIN_PASSWORD_LEN} belgi bo'lsin. Qaytadan yozing:")
        return
    d = await state.get_data()
    f, login = d.get("filial"), d.get("login")
    try:
        save_filial_password(f, login, pwd)
    except INTEGRITY_ERRORS:
        await state.clear()
        await m.answer("❌ Bu login band. Qaytadan urinib ko'ring.", reply_markup=boss_kb())
        return
    await state.clear()
    await m.answer(f"✅ {f} uchun login «{login}» saqlandi. Parolni filial xodimiga yetkazing.\n"
                   "Shu filialdan avval kirganlar tizimdan chiqarildi.", reply_markup=boss_kb())


# =====================================================================
# 📑 AKT SVERKA (nazoratchi, rahbar va filialning o'zi uchun)
# =====================================================================
AKT_PERIODS = {"m": "Shu oy", "p": "O'tgan oy", "a": "Hamma vaqt"}


def akt_prefix(code: str) -> str:
    n = now_dt()
    if code == "m":
        return n.strftime("%Y-%m")
    if code == "p":
        return (n.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    return ""


def akt_period_kb(filial: str):
    fid = FILIAL_IDS.get(filial)
    return kb([(f"📅 {title}", f"akt:{fid}:{code}") for code, title in AKT_PERIODS.items()], 3)


def build_akt(filial: str, code: str):
    """Filial bilan solishtirma dalolatnoma: davr boshidagi qarz, harakatlar (qoldiq bilan), davr oxiridagi qarz."""
    prefix = akt_prefix(code)
    like = prefix + "%"
    with tx() as t:
        opening = 0.0
        if prefix:
            opening = (_num(t.val("SELECT COALESCE(SUM(total),0) AS v FROM book_gives WHERE filial=? AND dt<?", (filial, prefix)))
                       - _num(t.val("SELECT COALESCE(SUM(amount),0) AS v FROM filial_payments WHERE filial=? AND dt<?",
                                    (filial, prefix))))
        moves = t.all("SELECT dt, id, 'g' AS k, kind, book_name, level_name, qty, price, total AS amount, user_name "
                      "FROM book_gives WHERE filial=? AND dt LIKE ? "
                      "UNION ALL SELECT dt, id, 'p' AS k, kind, '' AS book_name, '' AS level_name, 0 AS qty, "
                      "0 AS price, amount, user_name FROM filial_payments WHERE filial=? AND dt LIKE ? ORDER BY 1, 2",
                      (filial, like, filial, like))
        sales = t.all("SELECT dt, book_name, level_name, qty, price, total, user_name FROM filial_sales "
                      "WHERE filial=? AND dt LIKE ? ORDER BY id", (filial, like))
        fixes = t.all("SELECT dt, pay_dt, old_amount, new_amount, reason, user_name FROM payment_fixes "
                      "WHERE filial=? AND dt LIKE ? ORDER BY id", (filial, like))
    bal, plus, minus, data = opening, 0.0, 0.0, []
    data.append(["", "Davr boshidagi qarz", "", "", "", "", "", round(opening, 2), ""])
    for r in moves:
        amount = _num(r["amount"])
        if r["k"] == "p":
            effect, info = -amount, ""
            act = {"cancel": "To'lov bekor qilindi", "fix": "To'lov tuzatildi"}.get(r["kind"], "Qarz to'landi")
        else:
            effect, info = amount, f"{r['book_name']} / {r['level_name']}"
            act = {"return": "Kitob qaytarildi", "cancel": "Bekor qilish (teskari yozuv)"}.get(r["kind"], "Kitob olindi")
        debit, credit = max(effect, 0), max(-effect, 0)
        bal += debit - credit
        plus, minus = plus + debit, minus + credit
        data.append([fmt_dt(r["dt"]), act, info, abs(int(r["qty"] or 0)) or "", _num(r["price"]) or "",
                     debit or "", credit or "", round(bal, 2), r["user_name"] or ""])
    title = AKT_PERIODS[code] + (f" ({prefix})" if prefix else "")
    wb = Workbook()
    wb.remove(wb.active)
    ws = add_sheet(wb, "Akt sverka", ["Sana", "Amal", "Kitob", "Soni", "Narx", "Qarzga qo'shildi",
                                      "Qarzdan ayrildi (to'lov/qaytarish)", "Qoldiq qarz", "Kim kiritdi"],
                   data, money_cols=(5, 6, 7, 8), total_cols=(6, 7))
    for row in ([], ["Filial", filial], ["Davr", title], ["Davr boshidagi qarz", round(opening, 2)],
                ["Qarzga qo'shildi", round(plus, 2)], ["Qarzdan ayrildi", round(minus, 2)],
                ["Davr oxiridagi qarz", round(bal, 2)], [], ["Tuzilgan sana", now_dt().strftime("%d.%m.%Y %H:%M")],
                [], ["Nazoratchi imzosi:", "____________________"], ["Filial vakili imzosi:", "____________________"]):
        ws.append(row)
        if len(row) == 2 and isinstance(row[1], float):
            ws.cell(row=ws.max_row, column=2).number_format = MONEY_FORMAT
            ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    add_sheet(wb, "Sotuvlar (ma'lumot uchun)", ["Sana", "Kitob", "Daraja", "Soni", "Narx", "Summa", "Kim kiritdi"],
              [[fmt_dt(r["dt"]), r["book_name"], r["level_name"], int(r["qty"]), _num(r["price"]), _num(r["total"]),
                r["user_name"] or ""] for r in sales], money_cols=(5, 6), total_cols=(4, 6))
    if fixes:
        add_sheet(wb, "To'lov tuzatishlari", ["Tuzatilgan sana", "To'lov sanasi", "Eski summa", "Yangi summa", "Sabab", "Kim"],
                  [[fmt_dt(r["dt"]), fmt_dt(r["pay_dt"]), _num(r["old_amount"]), _num(r["new_amount"]), r["reason"],
                    r["user_name"] or ""] for r in fixes], money_cols=(3, 4))
    buf = io.BytesIO()
    wb.save(buf)
    safe = "".join(ch if ch.isalnum() else "_" for ch in filial)
    caption = (f"📑 Akt sverka: {filial}\n📅 Davr: {title}\n\n"
               f"Davr boshidagi qarz: {debt_label(opening)}\n"
               f"➕ Qarzga qo'shildi (olingan kitoblar): {fmt_money(plus)}\n"
               f"➖ Ayrildi (to'lovlar va qaytarilgan kitoblar): {fmt_money(minus)}\n"
               f"💳 Davr oxiridagi qarz: {debt_label(bal)}")
    return f"akt_sverka_{safe}_{prefix or 'hammasi'}.xlsx", buf.getvalue(), caption


async def akt_menu(m: Message, state: FSMContext, role: Optional[str], filial: Optional[str]):
    if role == ROLE_FILIAL:
        await state.clear()
        await m.answer("📑 Akt sverka — qaysi davr uchun?", reply_markup=akt_period_kb(filial))
        return
    if role == ROLE_CTRL:
        await fresh(state, action="akt")
    else:
        await state.clear()
        await state.update_data(action="akt")
    await m.answer("📑 Akt sverka — qaysi filial?", reply_markup=filials_kb())


async def akt_send(c: CallbackQuery, role: Optional[str], filial: Optional[str]):
    _, fid, code = (c.data.split(":") + ["", ""])[:3]
    f = filial_by_id(fid)
    if not f or code not in AKT_PERIODS or (role == ROLE_FILIAL and f != filial):
        await c.message.answer("Bu tugma eskirgan. Qaytadan tanlang.", reply_markup=role_kb(role))
        return
    name, data, caption = build_akt(f, code)
    await c.message.answer_document(BufferedInputFile(data, filename=name), caption=caption, reply_markup=role_kb(role))


for _r in (filial_r, ctrl_r, boss_r):
    _r.message.register(akt_menu, F.text == BTN_AKT)
    _r.callback_query.register(akt_send, F.data.startswith("akt:"))


# =====================================================================
# RAHBAR: 🏢 Filiallarni boshqarish (qo'shish, nomini o'zgartirish, yopish)
# =====================================================================
FILIAL_TABLES = ["book_gives", "filial_stock", "filial_sales", "filial_payments", "filial_accounts", "auth_sessions",
                 "item_gives", "water_sales", "filial_lots", "payment_fixes", "orders", "sms_log", "sale_fixes", "secret_log"]


def filial_row(fid):
    try:
        return one("SELECT * FROM filials WHERE id=?", (int(fid),))
    except (TypeError, ValueError):
        return None


def filial_name_error(name: str, exclude_id=None) -> Optional[str]:
    if not (2 <= len(name) <= 40):
        return "Nom 2–40 belgi bo'lsin."
    if name in MENU_TEXTS or name.startswith("/"):
        return "Bu nom tugma nomi bilan bir xil. Boshqa nom yozing."
    r = one("SELECT id FROM filials WHERE name=?", (name,))
    if r and r["id"] != exclude_id:
        return "Bunday nomli filial bor. Boshqa nom yozing."
    return None


@boss_r.message(F.text == BTN_B_FMANAGE)
async def b_fmanage(m: Message, state: FSMContext):
    await state.clear()
    data = rows("SELECT id, name, active FROM filials ORDER BY active DESC, id")
    accs = {r["filial"] for r in rows("SELECT filial FROM filial_accounts")}
    with tx() as t:
        lines = [f"• {r['name']}{'' if r['active'] else ' (yopilgan)'} — qarz {debt_label(filial_debt(t, r['name']))}"
                 f"{'' if r['name'] in accs else ', login yo‘q'}" for r in data]
    await m.answer("🏢 Filiallar:\n\n" + "\n".join(lines) + "\n\nFilialni tanlang yoki yangisini qo'shing:",
                   reply_markup=kb([("➕ Yangi filial qo'shish", "fm:add")] +
                                   [(("" if r["active"] else "🙈 ") + r["name"], f"fm:{r['id']}") for r in data], 2))


@boss_r.callback_query(F.data.startswith("fm:"))
async def b_fm_pick(c: CallbackQuery, state: FSMContext):
    arg = c.data.split(":")[1]
    await state.clear()
    if arg == "add":
        await state.update_data(action="fadd")
        await state.set_state(BossForm.fname)
        await safe_edit(c, "➕ Yangi filial nomini yozing (masalan: 14-Yunusobod):")
        return
    r = filial_row(arg)
    if not r:
        await safe_edit(c, "Filial topilmadi.")
        return
    with tx() as t:
        debt = filial_debt(t, r["name"])
        stock = int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_stock WHERE filial=?", (r["name"],)) or 0)
    btns = [("✏️ Nomini o'zgartirish", f"fmr:{r['id']}")]
    btns.append(("🙈 Filialni yopish", f"fmoff:{r['id']}") if r["active"] else ("👁 Qayta ochish", f"fmon:{r['id']}"))
    await safe_edit(c, f"🏢 {r['name']} ({'faol' if r['active'] else 'yopilgan'})\n💳 Qarz: {debt_label(debt)}\n"
                       f"📚 Kitob: {stock} ta", reply_markup=kb(btns))


@boss_r.callback_query(F.data.startswith("fmp:"))
async def b_fm_phone(c: CallbackQuery, state: FSMContext):
    r = filial_row(c.data.split(":")[1])
    if not r:
        await safe_edit(c, "Filial topilmadi.")
        return
    await state.clear()
    await state.update_data(fid=r["id"])
    await state.set_state(BossForm.fphone)
    await safe_edit(c, f"📱 {r['name']}\nTo'lov SMS i boradigan telefon raqamini yozing (masalan: +998 90 123 45 67). "
                       "O'chirish uchun 0 yozing:")


@boss_r.message(BossForm.fphone, NOT_MENU)
async def b_fm_phone_input(m: Message, state: FSMContext):
    raw = (m.text or "").strip()
    phone = None if raw == "0" else normalize_phone(raw)
    if raw != "0" and not phone:
        await m.answer("❌ Raqam noto'g'ri. O'zbekiston raqamini yozing, masalan: +998 90 123 45 67")
        return
    fid = (await state.get_data()).get("fid")
    execute("UPDATE filials SET phone=? WHERE id=?", (phone, fid))
    await state.clear()
    await m.answer(f"✅ Telefon saqlandi: {phone or 'o‘chirildi'}", reply_markup=boss_kb())


@boss_r.callback_query(F.data.startswith("fmr:"))
async def b_fm_rename(c: CallbackQuery, state: FSMContext):
    r = filial_row(c.data.split(":")[1])
    if not r:
        await safe_edit(c, "Filial topilmadi.")
        return
    await state.clear()
    await state.update_data(action="frename", fid=r["id"])
    await state.set_state(BossForm.fname)
    await safe_edit(c, f"✏️ {r['name']}\nYangi nomini yozing. Barcha tarix va qarz yangi nomga o'tadi:")


@boss_r.callback_query(F.data.startswith(("fmoff:", "fmon:")))
async def b_fm_toggle(c: CallbackQuery):
    cmd, fid = c.data.split(":")
    r = filial_row(fid)
    if not r:
        await safe_edit(c, "Filial topilmadi.")
        return
    if cmd == "fmoff":
        with tx() as t:
            debt = filial_debt(t, r["name"])
            stock = int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_stock WHERE filial=?", (r["name"],)) or 0)
        if debt != 0 or stock > 0:
            await safe_edit(c, f"❌ {r['name']} ni yopib bo'lmaydi: qarz {debt_label(debt)}, kitob {stock} ta.\n"
                               "Avval kitoblarni qaytarib oling va qarzni yoping.")
            return
        execute("UPDATE filials SET active=0 WHERE id=?", (r["id"],))
        execute("DELETE FROM auth_sessions WHERE role=? AND filial=?", (ROLE_FILIAL, r["name"]))
        msg = f"🙈 {r['name']} yopildi. Ro'yxatlarda ko'rinmaydi, tarixi saqlanadi. Xohlasangiz qayta ochish mumkin."
    else:
        execute("UPDATE filials SET active=1 WHERE id=?", (r["id"],))
        msg = f"👁 {r['name']} qayta ochildi."
    reload_filials()
    SESSION_CACHE.clear()
    await safe_edit(c, msg)


@boss_r.message(BossForm.fname, NOT_MENU)
async def b_fm_name(m: Message, state: FSMContext):
    name = " ".join((m.text or "").split())
    d = await state.get_data()
    err = filial_name_error(name, d.get("fid"))
    if err:
        await m.answer("❌ " + err)
        return
    if d.get("action") == "fadd":
        execute("INSERT INTO filials(name, active, dt) VALUES(?,1,?)", (name, now()))
        msg = f"✅ «{name}» filiali qo'shildi.\nEndi «{BTN_B_LOGINS}» orqali unga login va parol bering."
    else:
        r = filial_row(d.get("fid"))
        if not r:
            await state.clear()
            await m.answer("Filial topilmadi.", reply_markup=boss_kb())
            return
        with tx() as t:
            t.run("UPDATE filials SET name=? WHERE id=?", (name, r["id"]))
            for table in FILIAL_TABLES:
                t.run(f"UPDATE {table} SET filial=? WHERE filial=?", (name, r["name"]))
        msg = f"✅ «{r['name']}» nomi «{name}» ga o'zgartirildi. Tarix, qarz va login saqlandi."
    reload_filials()
    SESSION_CACHE.clear()
    await state.clear()
    await m.answer(msg, reply_markup=boss_kb())


# =====================================================================
# RAHBAR: 👮 Nazoratchilar (har biriga alohida login)
# =====================================================================
@boss_r.message(F.text == BTN_B_CTRLS)
async def b_ctrls(m: Message, state: FSMContext):
    await state.clear()
    accs = rows("SELECT id, login, name FROM controller_accounts ORDER BY id")
    lines = []
    if CONTROLLER_LOGIN and CONTROLLER_PASSWORD:
        lines.append(f"• Asosiy nazoratchi — login «{CONTROLLER_LOGIN}» (.env / Railway da)")
    lines += [f"• {a['name']} — login «{a['login']}»" for a in accs]
    await m.answer("👮 Nazoratchilar:\n\n" + ("\n".join(lines) or "Hali yo'q") +
                   "\n\nHar bir nazoratchi o'z logini bilan kiradi, hisobotlarda kim kiritgani ko'rinadi.",
                   reply_markup=kb([("➕ Nazoratchi qo'shish", "ca:add")] +
                                   [(f"👮 {a['name']} ({a['login']})", f"ca:{a['id']}") for a in accs]))


@boss_r.callback_query(F.data.startswith("ca:"))
async def b_ctrl_pick(c: CallbackQuery, state: FSMContext):
    arg = c.data.split(":")[1]
    await state.clear()
    if arg == "add":
        await state.update_data(action="cadd")
        await state.set_state(BossForm.c_name)
        await safe_edit(c, "➕ Yangi nazoratchining ismini yozing (masalan: Alisher):")
        return
    a = one("SELECT * FROM controller_accounts WHERE id=?", (int(arg),))
    if not a:
        await safe_edit(c, "Nazoratchi topilmadi.")
        return
    await safe_edit(c, f"👮 {a['name']} — login «{a['login']}»",
                    reply_markup=kb([("🔑 Parolni o'zgartirish", f"cap:{a['id']}"), ("🗑 O'chirish", f"cad:{a['id']}")]))


@boss_r.callback_query(F.data.startswith(("cap:", "cad:", "cadok:")))
async def b_ctrl_action(c: CallbackQuery, state: FSMContext):
    cmd, cid = c.data.split(":")
    a = one("SELECT * FROM controller_accounts WHERE id=?", (int(cid),))
    if not a:
        await safe_edit(c, "Nazoratchi topilmadi.")
        return
    if cmd == "cap":
        await state.clear()
        await state.update_data(action="cpwd", cid=a["id"])
        await state.set_state(BossForm.c_pwd)
        await safe_edit(c, f"🔑 {a['name']}\nYangi parol yozing (kamida {MIN_PASSWORD_LEN} belgi). Xabaringiz chatdan o'chiriladi:")
    elif cmd == "cad":
        await safe_edit(c, f"❗ {a['name']} ({a['login']}) o'chirilsinmi? U botdan chiqariladi, kiritgan amallari saqlanadi.",
                        reply_markup=kb([("🗑 Ha, o'chirish", f"cadok:{a['id']}"), ("❌ Yo'q", "pfx")], 2))
    else:
        execute("DELETE FROM controller_accounts WHERE id=?", (a["id"],))
        execute("DELETE FROM auth_sessions WHERE role=? AND login=?", (ROLE_CTRL, a["login"]))
        SESSION_CACHE.clear()
        await safe_edit(c, f"✅ {a['name']} o'chirildi va botdan chiqarildi.")


@boss_r.callback_query(F.data == "pfx")
async def b_cancel_inline(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(c, "Bekor qilindi.")


@boss_r.message(BossForm.c_name, NOT_MENU)
async def b_ctrl_name(m: Message, state: FSMContext):
    name = " ".join((m.text or "").split())
    if not (2 <= len(name) <= 50):
        await m.answer("Ism 2–50 belgi bo'lsin.")
        return
    await state.update_data(cname=name)
    await state.set_state(BossForm.c_login)
    await m.answer(f"👮 {name}\nLogin yozing (3–50 belgi, bo'sh joysiz, masalan: alisher):")


@boss_r.message(BossForm.c_login, NOT_MENU)
async def b_ctrl_login(m: Message, state: FSMContext):
    login = (m.text or "").strip()
    if not (3 <= len(login) <= 50) or " " in login:
        await m.answer("Login 3–50 belgi bo'lsin va bo'sh joy bo'lmasin.")
        return
    if login == CONTROLLER_LOGIN or one("SELECT id FROM controller_accounts WHERE login=?", (login,)):
        await m.answer("❌ Bu login band. Boshqa login yozing.")
        return
    await state.update_data(clogin=login)
    await state.set_state(BossForm.c_pwd)
    await m.answer(f"Endi parol yozing (kamida {MIN_PASSWORD_LEN} belgi). Xabaringiz chatdan o'chiriladi:")


@boss_r.message(BossForm.c_pwd, NOT_MENU)
async def b_ctrl_pwd(m: Message, state: FSMContext):
    pwd = (m.text or "").strip()
    try:
        await m.delete()
    except Exception:
        pass
    if len(pwd) < MIN_PASSWORD_LEN:
        await m.answer(f"Parol kamida {MIN_PASSWORD_LEN} belgi bo'lsin. Qaytadan yozing:")
        return
    d = await state.get_data()
    salt = secrets.token_hex(16)
    try:
        if d.get("action") == "cpwd":
            execute("UPDATE controller_accounts SET pwd_hash=?, salt=? WHERE id=?", (hash_password(pwd, salt), salt, d.get("cid")))
            msg = "✅ Parol o'zgartirildi. Bu nazoratchi eski parol bilan kirgan qurilmalardan chiqarildi."
        else:
            execute("INSERT INTO controller_accounts(login, name, pwd_hash, salt, dt) VALUES(?,?,?,?,?)",
                    (d.get("clogin"), d.get("cname"), hash_password(pwd, salt), salt, now()))
            msg = (f"✅ Nazoratchi qo'shildi: {d.get('cname')}, login «{d.get('clogin')}».\n"
                   "Parolni unga yetkazing. U «👮 Nazoratchi» tugmasi orqali kiradi.")
    except INTEGRITY_ERRORS:
        msg = "❌ Bu login band. Qaytadan urinib ko'ring."
    SESSION_CACHE.clear()
    await state.clear()
    await m.answer(msg, reply_markup=boss_kb())


# =====================================================================
# 💾 Zaxira nusxa
# =====================================================================
BACKUP_TABLES = ["filials", "books", "levels", "book_stock", "book_gives", "filial_stock", "filial_lots", "lot_moves",
                 "filial_sales", "filial_payments", "payment_fixes", "filial_accounts", "controller_accounts", "items",
                 "item_stock", "item_gives", "water_sales", "meta", "orders",
                 "stock_ins", "price_history", "sms_log", "sale_fixes", "secret_log"]


def build_backup():
    """Hamma jadvallar JSON ko'rinishida (gzip). Parol xeshlari ham bor — faylni boshqalarga bermang."""
    data = {"created": now(), "version": 6, "tables": {}}
    with tx() as t:
        for table in BACKUP_TABLES:
            data["tables"][table] = [dict(r) for r in t.all(f"SELECT * FROM {table}")]
    raw = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
    return f"zaxira_{now_dt().strftime('%Y%m%d_%H%M')}.json.gz", gzip.compress(raw)


async def send_backup(bot: Bot, chat_ids):
    name, data = build_backup()
    xname, xdata = build_report("", "umumiy")
    for cid in chat_ids:
        try:
            await bot.send_document(cid, BufferedInputFile(data, filename=name),
                                    caption="💾 Kunlik zaxira nusxa (bazaning to'liq nusxasi). Faylni saqlab qo'ying, "
                                            "boshqalarga bermang.")
            await bot.send_document(cid, BufferedInputFile(xdata, filename=xname), caption="📊 Umumiy Excel hisobot.")
        except Exception as e:
            log.warning("Zaxira yuborilmadi (%s): %s", cid, e)


def boss_chat_ids():
    ids = {r["user_id"] for r in rows("SELECT user_id FROM auth_sessions WHERE role=?", (ROLE_BOSS,)) if get_session(r["user_id"])}
    if OWNER_ID:
        ids.add(OWNER_ID)
    return ids


@boss_r.message(F.text == BTN_B_BACKUP)
async def b_backup(m: Message, state: FSMContext, bot: Bot):
    await state.clear()
    await send_backup(bot, [m.chat.id])
    await m.answer("✅ Zaxira nusxa yuborildi.", reply_markup=boss_kb())


# =====================================================================
# Avtomatik ishlar: kunlik hisobot, kunlik zaxira, haftalik qarz eslatmasi
# =====================================================================
def meta_get(k):
    return val("SELECT v AS v FROM meta WHERE k=?", (k,))


def meta_set(k, v):
    execute("INSERT INTO meta(k, v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))


async def job_daily_report(bot: Bot):
    await deliver_report(bot, "kunlik", "🕘 Kunlik avtomatik hisobot\n\n" + boss_today_text() + "\n\n" + debtors_text(),
                         build_report(today_prefix(), "kunlik"))


async def job_backup(bot: Bot):
    await send_backup(bot, boss_chat_ids())


async def job_weekly_reminder(bot: Bot):
    sent = []
    with tx() as t:
        debtors = [(f, filial_debt(t, f)) for f in FILIALS]
        last = {f: t.one("SELECT dt, amount FROM filial_payments WHERE filial=? ORDER BY dt DESC, id DESC LIMIT 1", (f,))
                for f, d in debtors if d > 0}
    for f, d in debtors:
        if d <= 0:
            continue
        lp = last.get(f)
        lp_text = f"{fmt_dt(lp['dt'])} ({fmt_money(lp['amount'])})" if lp else "hali to'lov qilinmagan"
        n = await notify_filial(bot, f, f"🔔 Haftalik eslatma\n💳 Qarzingiz: {fmt_money(d)}\n"
                                        f"Oxirgi to'lov: {lp_text}\nIltimos, qarzni o'z vaqtida to'lang.")
        sent.append(f"• {f} — {fmt_money(d)}{'' if n else ' (botga kirgan xodim yo‘q, yetkazilmadi)'}")
    if sent:
        text = "🔔 Haftalik qarz eslatmasi filiallarga yuborildi:\n\n" + "\n".join(sent)
        await notify_role(bot, ROLE_BOSS, text)
        await notify_role(bot, ROLE_CTRL, text)


JOBS = [  # (kalit, soat, hafta kuni yoki None, funksiya)
    ("daily_report", DAILY_REPORT_HOUR, None, job_daily_report),
    ("daily_forms", DAILY_REPORT_HOUR, None, lambda bot: job_daily_forms(bot)),  # chiqim/kirim shablon hisobotlari
    ("backup", BACKUP_HOUR, None, job_backup),
    ("weekly_reminder", REMINDER_HOUR, REMINDER_WEEKDAY, job_weekly_reminder),
]


async def scheduler_loop(bot: Bot):
    """Har daqiqada tekshiradi. Ish o'sha kuni bajarilganini bazada eslab qoladi, shuning uchun bot qayta ishga
    tushsa ham ish ikki marta bajarilmaydi, belgilangan soatda bot o'chiq bo'lsa — yonishi bilan bajariladi."""
    while True:
        try:
            n = now_dt()
            today = n.strftime("%Y-%m-%d")
            for key, hour, weekday, fn in JOBS:
                if hour < 0 or n.hour < hour or (weekday is not None and n.weekday() != weekday):
                    continue
                if meta_get(f"job:{key}") == today:
                    continue
                meta_set(f"job:{key}", today)
                try:
                    await fn(bot)
                    log.info("Avtomatik ish bajarildi: %s", key)
                except Exception:
                    log.exception("Avtomatik ishda xato: %s", key)
        except Exception:
            log.exception("Rejalashtiruvchida xato")
        await asyncio.sleep(60)


# =====================================================================
# 🛡 ADMIN paneli (/admin): xato yoki o'zgargan amallarni orqaga qaytarish
# Hech narsa o'chirilmaydi: har bir bekor qilish teskari yozuv bo'lib, sababi bilan saqlanadi.
# =====================================================================
ADMIN_OPS = {  # tugma -> (amal, sarlavha)
    BTN_A_SALE: ("sale", "🛍 Qaysi filialda sotuv bekor qilinadi (o'quvchi kitobni qaytardi)?"),
    BTN_A_GIVE: ("give", "🚚 Qaysi filialga berilgan kitob bekor qilinadi (omborga qaytadi)?"),
    BTN_A_RET: ("ret", "↩️ Qaysi filialdan qaytarilgan kitob bekor qilinadi (yana filialga o'tadi)?"),
    BTN_A_PAY: ("pay", "💳 Qaysi filialning to'lovi bekor qilinadi yoki tuzatiladi?"),
}


def remaining_qty(t: Tx, table, r) -> int:
    """Asl amaldan hali bekor qilinmagan miqdor (qisman bekor qilishlar hisobga olinadi)."""
    done = int(t.val(f"SELECT COALESCE(SUM(qty),0) AS v FROM {table} WHERE ref_id=?", (r["id"],)) or 0)
    return int(r["qty"]) + done


def pay_effective(t: Tx, pid) -> float:
    r = t.one("SELECT amount FROM filial_payments WHERE id=?", (pid,))
    adj = t.val("SELECT COALESCE(SUM(amount),0) AS v FROM filial_payments WHERE ref_id=?", (pid,))
    return _num(r["amount"] if r else 0) + _num(adj)


def admin_candidates(op, filial=None):
    """Bekor qilish mumkin bo'lgan oxirgi 15 ta amal: [(id, tugma matni)]."""
    out = []
    with tx() as t:
        if op == "sale":
            for r in t.all("SELECT * FROM filial_sales WHERE filial=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0 "
                           "ORDER BY id DESC LIMIT 15", (filial,)):
                out.append((r["id"], f"{fmt_dt(r['dt'])} · {r['book_name']}/{r['level_name']} · {remaining_qty(t, 'filial_sales', r)} ta"))
        elif op in ("give", "ret"):
            kind = "give" if op == "give" else "return"
            for r in t.all("SELECT * FROM book_gives WHERE filial=? AND kind=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0 "
                           "ORDER BY id DESC LIMIT 15", (filial, kind)):
                out.append((r["id"], f"{fmt_dt(r['dt'])} · {r['book_name']}/{r['level_name']} · "
                                     f"{abs(remaining_qty(t, 'book_gives', r))} ta"))
        elif op == "pay":
            for r in t.all("SELECT * FROM filial_payments WHERE filial=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0 "
                           "ORDER BY id DESC LIMIT 15", (filial,)):
                out.append((r["id"], f"{fmt_dt(r['dt'])} · {fmt_money(pay_effective(t, r['id']))}"))
        elif op == "stock":
            for r in t.all("SELECT * FROM stock_ins WHERE ref_id IS NULL AND COALESCE(cancelled,0)=0 ORDER BY id DESC LIMIT 15"):
                out.append((r["id"], f"{fmt_dt(r['dt'])} · {r['book_name']}/{r['level_name']} · {remaining_qty(t, 'stock_ins', r)} ta"))
    return out


@admin_r.message(F.text == BTN_BACK)
async def a_back(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("🛡 Admin menyusi:", reply_markup=admin_kb())


@admin_r.message(F.text.in_(set(ADMIN_OPS)))
async def a_pick_op(m: Message, state: FSMContext):
    op, question = ADMIN_OPS[m.text]
    await state.clear()
    await state.update_data(op=op)
    await m.answer(question, reply_markup=filials_kb())


@admin_r.message(F.text == BTN_A_STOCK)
async def a_stock(m: Message, state: FSMContext):
    await state.clear()
    await state.update_data(op="stock")
    await a_show_list(m, "stock", None)


async def a_show_list(m: Message, op, filial):
    items = admin_candidates(op, filial)
    if not items:
        await m.answer("Bekor qilinadigan amal topilmadi.", reply_markup=filials_kb() if filial else admin_kb())
        return
    await m.answer(f"{filial + ' — ' if filial else ''}oxirgi amallar. Qaysi birini bekor qilasiz?",
                   reply_markup=kb([(label, f"ap:{op}:{rid}") for rid, label in items] + [("❌ Bekor qilish", "ax")]))


@admin_r.message(IsFilial())
async def a_filial(m: Message, state: FSMContext):
    if await state.get_state() in (AdminForm.fname.state, AdminForm.flogin.state):
        handler = {AdminForm.fname.state: a_filial_name, AdminForm.flogin.state: a_filial_login}.get(await state.get_state())
        if handler:
            return await handler(m, state)
    op = (await state.get_data()).get("op")
    if op not in ("sale", "give", "ret", "pay"):
        await m.answer("Avval menyudan amalni tanlang.", reply_markup=admin_kb())
        return
    await a_show_list(m, op, m.text)


@admin_r.callback_query(F.data == "ax")
async def a_cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(c, "Hech narsa o'zgarmadi.")
    await c.message.answer("🛡 Admin menyusi:", reply_markup=admin_kb())


ADMIN_TABLE = {"sale": "filial_sales", "give": "book_gives", "ret": "book_gives", "pay": "filial_payments", "stock": "stock_ins"}


@admin_r.callback_query(F.data.startswith("ap:"))
async def a_pick_record(c: CallbackQuery, state: FSMContext):
    _, op, rid = c.data.split(":")
    if op not in ADMIN_TABLE:
        return
    with tx() as t:
        r = t.one(f"SELECT * FROM {ADMIN_TABLE[op]} WHERE id=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0", (int(rid),))
        if not r:
            await safe_edit(c, "❌ Amal topilmadi yoki allaqachon bekor qilingan.")
            return
        if op == "pay":
            eff = pay_effective(t, r["id"])
        else:
            rem = abs(remaining_qty(t, ADMIN_TABLE[op], r))
            limit = rem
            if op == "give":  # filialda shu partiyadan qolgani bilan cheklanadi
                if r["lot_id"]:
                    limit = min(rem, int(t.val("SELECT qty_left AS v FROM filial_lots WHERE id=?", (r["lot_id"],)) or 0))
                limit = min(limit, filial_qty(t, r["filial"], r["level_id"]))
            elif op == "stock":
                limit = min(rem, central_qty(t, r["level_id"]))
            elif op == "ret":
                limit = rem if central_qty(t, r["level_id"]) >= rem else 0
    await state.clear()
    await state.update_data(op=op, rid=r["id"])
    who = f"\n👤 Kiritgan: {r['user_name'] or '-'}"
    if op == "pay":
        await safe_edit(c, f"💳 {r['filial']}\n📅 {fmt_dt(r['dt'])}\n💵 Summa: {fmt_money(eff)}{who}\n\nNima qilamiz?",
                        reply_markup=kb([("🗑 To'lovni to'liq bekor qilish", "apm:del"), ("✏️ Summani o'zgartirish", "apm:edit"),
                                         ("❌ Bekor qilish", "ax")]))
        return
    head = (f"📚 {r['book_name']} / {r['level_name']}\n📅 {fmt_dt(r['dt'])}"
            + (f"\n🏢 {r['filial']}" if op != "stock" else "") + who)
    if limit <= 0:
        reason = {"give": "bu partiyadagi kitoblar filialda sotilgan yoki qaytarilgan",
                  "stock": "bu kitoblar ombordan filiallarga berib bo'lingan",
                  "ret": "qaytarilgan kitoblar ombordan boshqa filialga berib bo'lingan"}.get(op, "")
        await safe_edit(c, f"{head}\n\n❌ Bekor qilib bo'lmaydi: {reason}.")
        return
    if op == "ret":  # qaytarish faqat to'liq bekor qilinadi
        await state.update_data(qty=limit)
        await state.set_state(AdminForm.reason)
        await safe_edit(c, f"{head}\n🔢 {limit} ta qaytarilgan — hammasi yana filialga o'tadi.\n\nSababini yozing:")
        return
    await state.update_data(limit=limit)
    await state.set_state(AdminForm.qty)
    await safe_edit(c, f"{head}\n🔢 Bekor qilish mumkin: {limit} ta.\n\nNechtasini bekor qilamiz? (hammasi uchun {limit} yozing)")


@admin_r.callback_query(F.data.startswith("apm:"))
async def a_pay_mode(c: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    if d.get("op") != "pay" or not d.get("rid"):
        await safe_edit(c, "Bu tugma eskirgan.")
        return
    mode = c.data.split(":")[1]
    await state.update_data(mode=mode)
    if mode == "edit":
        await state.set_state(AdminForm.amount)
        await safe_edit(c, "To'g'ri summani yozing (masalan: 150000):")
    else:
        await state.set_state(AdminForm.reason)
        await safe_edit(c, "🗑 To'lov to'liq bekor qilinadi. Sababini yozing:")


@admin_r.message(AdminForm.qty, NOT_MENU)
async def a_qty(m: Message, state: FSMContext):
    q, d = parse_qty(m.text), await state.get_data()
    if q is None or q > int(d.get("limit") or 0):
        await m.answer(f"❌ 1 dan {d.get('limit')} gacha butun son yozing.")
        return
    await state.update_data(qty=q)
    await state.set_state(AdminForm.reason)
    await m.answer("Sababini yozing (masalan: «o'quvchi kitobni qaytarib berdi»):")


@admin_r.message(AdminForm.amount, NOT_MENU)
async def a_amount(m: Message, state: FSMContext):
    try:
        v = parse_money(m.text)
    except ValueError:
        await m.answer("❌ Faqat raqam bilan summa yozing.")
        return
    if v <= 0 or v > MAX_MONEY:
        await m.answer("❌ Summa 0 dan katta bo'lsin. To'liq bekor qilish uchun «🗑 To'lovni to'liq bekor qilish» ni tanlang.")
        return
    d = await state.get_data()
    with tx() as t:
        r = t.one("SELECT filial FROM filial_payments WHERE id=?", (d.get("rid"),))
        limit = filial_debt(t, r["filial"]) + pay_effective(t, d.get("rid")) if r else 0
    if v > limit:
        await m.answer(f"❌ Bu summada filial qarzdan ortiq to'lagan bo'lib qoladi. Eng ko'pi: {fmt_money(limit)}.")
        return
    await state.update_data(amount=v)
    await state.set_state(AdminForm.reason)
    await m.answer("Tuzatish sababini yozing:")


@admin_r.message(AdminForm.reason, NOT_MENU)
async def a_reason(m: Message, state: FSMContext):
    reason = " ".join((m.text or "").split())
    if not (3 <= len(reason) <= 300):
        await m.answer("Sababni 3–300 belgida yozing.")
        return
    d = await state.get_data()
    await state.update_data(reason=reason)
    op = d.get("op")
    if op == "pay":
        what = "to'liq bekor qilinadi" if d.get("mode") == "del" else f"summasi {fmt_money(d.get('amount'))} ga o'zgaradi"
    else:
        what = {"sale": "sotuvdan bekor qilinadi, kitob filial omboriga qaytadi",
                "give": "filialdan olinib markaziy omborga qaytadi, filial qarzi kamayadi",
                "ret": "yana filialga o'tadi, filial qarzi ko'payadi",
                "stock": "markaziy ombordan ayriladi"}[op]
        what = f"{d.get('qty')} ta {what}"
    await m.answer(f"Tasdiqlaysizmi?\n\n{what}.\nSabab: {reason}",
                   reply_markup=kb([("✅ Tasdiqlash", "aok"), ("❌ Bekor qilish", "ax")], 2))


def admin_apply(t: Tx, d: dict, uid, uname):
    """Admin amalini bajaradi. (javob matni, filial yoki None, filialga xabar) qaytaradi."""
    op, rid, reason = d["op"], int(d["rid"]), d["reason"]
    table = ADMIN_TABLE[op]
    r = t.one(f"SELECT * FROM {table} WHERE id=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0", (rid,))
    if not r:
        raise UserError("❌ Amal topilmadi yoki allaqachon bekor qilingan.")
    if op == "pay":
        f, eff = r["filial"], pay_effective(t, rid)
        new = 0 if d.get("mode") == "del" else _num(d.get("amount"))
        if filial_debt(t, f) + eff - new < 0:
            raise UserError("❌ Bu summada filial qarzdan ortiq to'lagan bo'lib qoladi.")
        kind = "cancel" if new == 0 else "fix"
        t.run("INSERT INTO filial_payments(dt,filial,amount,debt_after,kind,ref_id,note,user_id,user_name) "
              "VALUES(?,?,?,?,?,?,?,?,?)", (now(), f, new - eff, round(filial_debt(t, f) + eff - new, 2), kind, rid, reason,
                                            uid, uname))
        if new == 0:
            t.run("UPDATE filial_payments SET cancelled=1 WHERE id=?", (rid,))
        t.run("INSERT INTO payment_fixes(dt,payment_id,filial,pay_dt,old_amount,new_amount,reason,user_id,user_name) "
              "VALUES(?,?,?,?,?,?,?,?,?)", (now(), rid, f, r["dt"], eff, new, reason, uid, uname))
        debt = filial_debt(t, f)
        what = "bekor qilindi" if new == 0 else f"{fmt_money(eff)} → {fmt_money(new)} ga tuzatildi"
        text = f"{fmt_dt(r['dt'])} dagi {fmt_money(eff)} qarz to'lovi {what}.\nSabab: {reason}\n💳 Hozirgi qarz: {debt_label(debt)}"
        return f"✅ {f}: {text}", f, f"ℹ️ {text}"
    q = int(d["qty"])
    name = f"{r['book_name']} / {r['level_name']}"
    rem = abs(remaining_qty(t, table, r))
    if q <= 0 or q > rem:
        raise UserError("❌ Miqdor noto'g'ri (boshqa birov allaqachon bekor qilgan bo'lishi mumkin).")
    full = q == rem
    if op == "sale":
        f = r["filial"]
        add_filial(t, f, r["level_id"], q)
        value = lots_restore_partial(t, "sale", rid, f, r["level_id"], q, _num(r["price"]))
        insert_reversal(t, table, r, uid, uname, qty=-q, total=-value, note=reason, full=full)
        text = f"Sotuv bekor qilindi: {name}, {q} ta ({fmt_money(value)}). Kitob filial omboriga qaytdi.\nSabab: {reason}"
        return f"✅ {f}: {text}", f, f"ℹ️ Admin: {text}\n📚 Endi filialda: {filial_qty(t, f, r['level_id'])} ta"
    if op == "give":
        f, price = r["filial"], _num(r["price"])
        if r["lot_id"] and t.run("UPDATE filial_lots SET qty_left=qty_left-? WHERE id=? AND qty_left>=?",
                                 (q, r["lot_id"], q)).rowcount != 1:
            raise UserError("❌ Bu partiyadagi kitoblarning bir qismi filialda sotilgan yoki qaytarilgan.\n"
                            "Avval o'sha sotuvni bekor qiling, keyin berishni bekor qiling.")
        if t.run("UPDATE filial_stock SET qty=qty-? WHERE filial=? AND level_id=? AND qty>=?",
                 (q, f, r["level_id"], q)).rowcount != 1:
            raise UserError("❌ Filialda bu kitobdan yetarli qolmagan.")
        if not r["lot_id"]:
            lots_take(t, "undo", rid, f, r["level_id"], q)
        add_central(t, r["level_id"], q)
        insert_reversal(t, table, r, uid, uname, qty=-q, total=-q * price, note=reason, full=full)
        debt = filial_debt(t, f)
        text = (f"Filialga berish bekor qilindi: {name}, {q} ta ({fmt_money(q * price)}). Kitob markaziy omborga qaytdi.\n"
                f"Sabab: {reason}\n💳 Qarz: {debt_label(debt)}")
        return f"✅ {f}: {text}", f, f"ℹ️ Admin: {text}"
    if op == "ret":
        f = r["filial"]
        if t.run("UPDATE book_stock SET qty=qty-? WHERE level_id=? AND qty>=?", (q, r["level_id"], q)).rowcount != 1:
            raise UserError("❌ Qaytarilgan kitoblar ombordan boshqa filialga berib bo'lingan.")
        add_filial(t, f, r["level_id"], q)
        lots_restore(t, "return", rid, f, r["level_id"], q, _num(r["price"]))
        insert_reversal(t, table, r, uid, uname, note=reason)
        debt = filial_debt(t, f)
        text = (f"Qaytarish bekor qilindi: {name}, {q} ta yana filialga o'tdi ({fmt_money(-_num(r['total']))}).\n"
                f"Sabab: {reason}\n💳 Qarz: {debt_label(debt)}")
        return f"✅ {f}: {text}", f, f"ℹ️ Admin: {text}"
    # stock
    if t.run("UPDATE book_stock SET qty=qty-? WHERE level_id=? AND qty>=?", (q, r["level_id"], q)).rowcount != 1:
        raise UserError("❌ Omborda yetarli qolmagan (filiallarga berib bo'lingan).")
    insert_reversal(t, table, r, uid, uname, qty=-q, note=reason, full=full)
    return (f"✅ Ombor kirimi bekor qilindi: {name}, {q} ta. Omborda qoldi: {central_qty(t, r['level_id'])} ta.\n"
            f"Sabab: {reason}"), None, None


@admin_r.callback_query(F.data == "aok")
async def a_confirm(c: CallbackQuery, state: FSMContext, bot: Bot):
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    d = await state.get_data()
    if not d.get("reason") or d.get("op") not in ADMIN_TABLE:
        await state.clear()
        await c.message.answer("Bu tugma eskirgan.", reply_markup=admin_kb())
        return
    try:
        with tx() as t:
            msg, f, note = admin_apply(t, d, c.from_user.id, user_name(c))
    except UserError as e:
        await state.clear()
        await c.message.answer(e.text, reply_markup=admin_kb())
        return
    await state.clear()
    log.info("Admin amali: %s id=%s qty=%s user_id=%s", d.get("op"), d.get("rid"), d.get("qty"), c.from_user.id)
    await c.message.answer(msg, reply_markup=admin_kb())
    if f and note:
        await notify_filial(bot, f, note)
    await notify_role(bot, ROLE_BOSS, "🛡 Admin amali\n" + msg[2:])


@admin_r.message(F.text == BTN_A_LOG)
async def a_log(m: Message, state: FSMContext):
    await state.clear()
    data = []
    for table, label in (("filial_sales", "Sotuv"), ("book_gives", "Berish/qaytarish"), ("filial_payments", "To'lov"),
                         ("stock_ins", "Ombor kirimi")):
        for r in rows(f"SELECT * FROM {table} WHERE ref_id IS NOT NULL ORDER BY id DESC LIMIT 20"):
            amount = (fmt_money(r["amount"]) if table == "filial_payments" else f"{abs(int(r['qty']))} ta")
            where = r["filial"] if "filial" in r.keys() else "Ombor"
            data.append((str(r["dt"]), f"{fmt_dt(r['dt'])} — {label}: {where}, {amount} — {r['note'] or '-'} "
                                       f"({r['user_name'] or '-'})"))
    data.sort(reverse=True)
    await send_long(m, "📜 Bekor qilishlar va tuzatishlar (oxirgilari):\n\n" +
                    ("\n".join(x[1] for x in data[:40]) or "Hali yo'q"), reply_markup=admin_kb())


@admin_r.message(F.text == BTN_A_XLS)
async def a_xls(m: Message, state: FSMContext):
    await state.clear()
    await send_report(m, "", "umumiy", "📊 Umumiy hisobot. «Amallar jurnali» varag'ida hamma amallar va bekor qilishlar bor.",
                      admin_kb())


# =====================================================================
# 🛒 KITOB ZAKASLARI: filial zakas beradi (faqat ORDER_DAYS kunlari), nazoratchi bajaradi yoki rad etadi
# =====================================================================
ORDER_STATUS_UZ = {"new": "🆕 yangi", "done": "✅ bajarildi", "rejected": "❌ rad etildi", "cancelled": "🚫 filial bekor qildi"}
WEEKDAYS_UZ = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]


ORDER_SATURDAYS = 4  # nechta shanba sanasi taklif qilinadi


def order_dates() -> list:
    """Yetkazish sanalari: bugundan keyingi navbatdagi shanbalar (faqat shanba)."""
    today = now_dt().date()
    first = today + timedelta(days=(5 - today.weekday()) % 7 or 7)
    return [first + timedelta(days=7 * i) for i in range(ORDER_SATURDAYS)]


def order_line(r, with_filial=True) -> str:
    dd = str(r["deliver_date"])
    return (f"#{r['id']} {('· ' + r['filial'] + ' ') if with_filial else ''}· {r['book_name']} / {r['level_name']} · "
            f"{r['qty']} ta · 🗓 {dd[8:10]}.{dd[5:7]} · {ORDER_STATUS_UZ.get(r['status'], r['status'])}")


@filial_r.message(F.text == BTN_F_ORDER)
async def f_order(m: Message, state: FSMContext):
    await state.clear()
    if now_dt().weekday() not in ORDER_DAYS:
        days = ", ".join(WEEKDAYS_UZ[i] for i in sorted(ORDER_DAYS))
        await m.answer(f"⛔ Zakas faqat {days} kunlari qabul qilinadi.", reply_markup=filial_kb())
        return
    bs = rows("SELECT b.id, b.name FROM books b WHERE COALESCE(b.archived,0)=0 AND EXISTS (SELECT 1 FROM levels l "
              "WHERE l.book_id=b.id AND COALESCE(l.archived,0)=0) ORDER BY b.id")
    if not bs:
        await m.answer("Hozircha zakas qilinadigan kitob yo'q.", reply_markup=filial_kb())
        return
    await m.answer("🛒 Kitob zakasi\nQaysi fan?", reply_markup=kb([(b["name"], f"ob:{b['id']}") for b in bs] +
                                                                  [("❌ Bekor qilish", "ox")], 2))


@filial_r.callback_query(F.data == "ox")
async def f_order_cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(c, "Zakas bekor qilindi.")
    await c.message.answer("Filial menyusi:", reply_markup=filial_kb())


@filial_r.callback_query(F.data.startswith("ob:"))
async def f_order_book(c: CallbackQuery):
    bid = int(c.data.split(":")[1])
    book = one("SELECT name FROM books WHERE id=?", (bid,))
    ls = rows("SELECT id, name FROM levels WHERE book_id=? AND COALESCE(archived,0)=0 ORDER BY id", (bid,))
    if not book or not ls:
        await safe_edit(c, "Bu fanda kitob topilmadi.")
        return
    await safe_edit(c, f"🛒 {book['name']}\nQaysi kitob?",
                    reply_markup=kb([(lv["name"], f"ol:{lv['id']}") for lv in ls] + [("❌ Bekor qilish", "ox")], 1))


@filial_r.callback_query(F.data.startswith("ol:"))
async def f_order_level(c: CallbackQuery, state: FSMContext):
    with tx() as t:
        lev = level_info(t, int(c.data.split(":")[1]))
    if not lev:
        await safe_edit(c, "Kitob topilmadi.")
        return
    await state.clear()
    await state.update_data(o_level=lev["id"])
    await state.set_state(FilialForm.order_qty)
    await safe_edit(c, f"🛒 {lev['book_name']} / {lev['name']}\nNechta kerak? Sonini yozing:")


@filial_r.message(FilialForm.order_qty, NOT_MENU)
async def f_order_qty(m: Message, state: FSMContext):
    q = parse_qty(m.text)
    if q is None or q > 10000:
        await m.answer("❌ 1 dan 10 000 gacha butun son yozing.")
        return
    d = await state.get_data()
    with tx() as t:
        lev = level_info(t, d.get("o_level"))
    if not lev:
        await state.clear()
        await m.answer("Kitob topilmadi.", reply_markup=filial_kb())
        return
    await state.update_data(o_qty=q, o_date=None)
    await state.set_state(None)
    price = _num(lev["sell_price"])
    await m.answer(f"Tasdiqlaysizmi?\n\n📚 {lev['book_name']} / {lev['name']}\n🔢 {q} ta"
                   + (f" (taxminan {fmt_money(price * q)})" if price > 0 else ""),
                   reply_markup=kb([("✅ Tasdiqlash", "oq"), ("❌ Bekor qilish", "ox")], 2))


@filial_r.callback_query(F.data == "oq")
async def f_order_pick_date(c: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    if not d.get("o_level") or not d.get("o_qty"):
        await safe_edit(c, "Bu tugma eskirgan. Zakasni qaytadan boshlang.")
        return
    await safe_edit(c, "🗓 Qaysi shanbaga yetkazilsin?",
                    reply_markup=kb([(x.strftime("%d.%m.%Y") + " (shanba)", f"od:{x.isoformat()}") for x in order_dates()] +
                                    [("❌ Bekor qilish", "ox")], 2))


@filial_r.callback_query(F.data.startswith("od:"))
async def f_order_date(c: CallbackQuery, state: FSMContext):
    day = c.data.split(":", 1)[1]
    d = await state.get_data()
    if day not in {x.isoformat() for x in order_dates()} or not d.get("o_level") or not d.get("o_qty"):
        await safe_edit(c, "Bu sana eskirgan. Zakasni qaytadan boshlang.")
        return
    with tx() as t:
        lev = level_info(t, d["o_level"])
    await state.update_data(o_date=day)
    await safe_edit(c, f"Zakasni yuboraymi?\n\n📚 {lev['book_name']} / {lev['name']}\n🔢 {d['o_qty']} ta\n"
                       f"🗓 Yetkazish: {day[8:10]}.{day[5:7]}.{day[:4]} (shanba)",
                    reply_markup=kb([("✅ Tasdiqlash va yuborish", "ook"), ("❌ Bekor qilish", "ox")], 1))


@filial_r.callback_query(F.data == "ook")
async def f_order_send(c: CallbackQuery, state: FSMContext, bot: Bot, filial: str):
    d = await state.get_data()
    await state.clear()
    if not d.get("o_level") or not d.get("o_qty") or not d.get("o_date"):
        await safe_edit(c, "Bu tugma eskirgan. Zakasni qaytadan boshlang.")
        return
    if now_dt().weekday() not in ORDER_DAYS:
        await safe_edit(c, "⛔ Zakas qabul qilish vaqti tugadi.")
        return
    with tx() as t:
        lev = level_info(t, d["o_level"])
        oid = t.insert("INSERT INTO orders(dt,filial,level_id,book_name,level_name,qty,deliver_date,status,user_id,user_name) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?)", (now(), filial, lev["id"], lev["book_name"], lev["name"], int(d["o_qty"]),
                                                       d["o_date"], "new", c.from_user.id, user_name(c)))
        r = t.one("SELECT * FROM orders WHERE id=?", (oid,))
    await safe_edit(c, f"✅ Zakas yuborildi!\n{order_line(r, False)}\nNazoratchi ko'rib chiqadi, natija haqida xabar keladi.")
    await c.message.answer("Filial menyusi:", reply_markup=filial_kb())
    text = f"🛒 Yangi zakas tushdi!\n{order_line(r)}\n👤 {r['user_name']}"
    await notify_role(bot, ROLE_CTRL, text + f"\n\n«{BTN_C_ORDERS}» bo'limida ko'ring.")
    await notify_role(bot, ROLE_ADMIN, text)
    await notify_role(bot, ROLE_BOSS, text)


@filial_r.message(F.text == BTN_F_ORDERS)
async def f_orders(m: Message, state: FSMContext, filial: str):
    await state.clear()
    data = rows("SELECT * FROM orders WHERE filial=? ORDER BY id DESC LIMIT 15", (filial,))
    if not data:
        await m.answer("Hali zakas yo'q.", reply_markup=filial_kb())
        return
    new = [r for r in data if r["status"] == "new"]
    await m.answer("📋 Zakaslarim (oxirgi 15 ta):\n\n" + "\n".join(order_line(r, False) +
                   (f"\n   Izoh: {r['note']}" if r["note"] else "") for r in data),
                   reply_markup=kb([(f"🚫 #{r['id']} ni bekor qilish", f"ofc:{r['id']}") for r in new]) if new else filial_kb())


@filial_r.callback_query(F.data.startswith("ofc:"))
async def f_order_withdraw(c: CallbackQuery, bot: Bot, filial: str):
    oid = int(c.data.split(":")[1])
    with tx() as t:
        ok = t.run("UPDATE orders SET status='cancelled', done_dt=?, done_by=? WHERE id=? AND filial=? AND status='new'",
                   (now(), user_name(c), oid, filial)).rowcount == 1
        r = t.one("SELECT * FROM orders WHERE id=?", (oid,))
    if not ok:
        await safe_edit(c, "❌ Bu zakasni bekor qilib bo'lmaydi (allaqachon ko'rib chiqilgan).")
        return
    await safe_edit(c, f"🚫 Zakas #{oid} bekor qilindi.")
    await notify_role(bot, ROLE_CTRL, f"🚫 Filial zakasni bekor qildi:\n{order_line(r)}")


# ---------- Nazoratchi va admin: zakaslar ro'yxati ----------
def orders_overview() -> Tuple[str, list]:
    data = rows("SELECT * FROM orders WHERE status='new' ORDER BY deliver_date, filial, id")
    if not data:
        return "🛒 Yangi zakas yo'q. ✅", []
    lines, by_date = ["🛒 Yangi zakaslar:\n"], {}
    for r in data:
        by_date.setdefault(r["deliver_date"], {}).setdefault(f"{r['book_name']} / {r['level_name']}", 0)
        by_date[r["deliver_date"]][f"{r['book_name']} / {r['level_name']}"] += int(r["qty"])
        lines.append(order_line(r))
    lines.append("\n📦 Sanalar bo'yicha jami tayyorlash kerak:")
    for day, books in by_date.items():
        lines.append(f"🗓 {str(day)[8:10]}.{str(day)[5:7]}: " + ", ".join(f"{b} — {q} ta" for b, q in books.items()))
    return "\n".join(lines), data


async def orders_menu(m: Message, state: FSMContext, role: Optional[str]):
    await state.clear()
    text, data = orders_overview()
    done = rows("SELECT * FROM orders WHERE status<>'new' ORDER BY id DESC LIMIT 5")
    if done:
        text += "\n\nOxirgi ko'rib chiqilganlar:\n" + "\n".join(order_line(r) for r in done)
    markup = kb([(f"#{r['id']} {r['filial']} · {r['level_name']} · {r['qty']} ta", f"oc:{r['id']}") for r in data[:30]]) \
        if data else role_kb(role)
    await send_long(m, text, reply_markup=markup)


async def order_card(c: CallbackQuery, role: Optional[str]):
    r = one("SELECT * FROM orders WHERE id=?", (int(c.data.split(":")[1]),))
    if not r or r["status"] != "new":
        await safe_edit(c, "Bu zakas allaqachon ko'rib chiqilgan.")
        return
    with tx() as t:
        cq = central_qty(t, r["level_id"])
    btns = ([("🚚 Kitobni berish (zakasni bajarish)", f"ogv:{r['id']}")] if role == ROLE_CTRL else []) + \
        [("❌ Rad etish", f"orj:{r['id']}")]
    await safe_edit(c, f"{order_line(r)}\n👤 Zakas bergan: {r['user_name']}\n📅 Berilgan vaqt: {fmt_dt(r['dt'])}\n"
                       f"📦 Markaziy omborda: {cq} ta", reply_markup=kb(btns))


async def order_reject_start(c: CallbackQuery, state: FSMContext, role: Optional[str]):
    r = one("SELECT * FROM orders WHERE id=? AND status='new'", (int(c.data.split(":")[1]),))
    if not r:
        await safe_edit(c, "Bu zakas allaqachon ko'rib chiqilgan.")
        return
    await state.clear()
    await state.update_data(reject_order=r["id"])
    await state.set_state(OrderForm.reason)
    await safe_edit(c, f"❌ Zakas #{r['id']} rad etiladi. Sababini yozing:")


async def order_reject_reason(m: Message, state: FSMContext, bot: Bot, role: Optional[str]):
    reason = " ".join((m.text or "").split())
    if not (3 <= len(reason) <= 300):
        await m.answer("Sababni 3–300 belgida yozing.")
        return
    oid = (await state.get_data()).get("reject_order")
    await state.clear()
    with tx() as t:
        ok = t.run("UPDATE orders SET status='rejected', note=?, done_dt=?, done_by=? WHERE id=? AND status='new'",
                   (reason, now(), user_name(m), oid)).rowcount == 1
        r = t.one("SELECT * FROM orders WHERE id=?", (oid,))
    if not ok:
        await m.answer("Bu zakas allaqachon ko'rib chiqilgan.", reply_markup=role_kb(role))
        return
    await m.answer(f"❌ Zakas #{oid} rad etildi.", reply_markup=role_kb(role))
    await notify_filial(bot, r["filial"], f"❌ Zakasingiz rad etildi:\n{order_line(r, False)}\nSabab: {reason}")


for _r in (ctrl_r, admin_r):
    _r.message.register(orders_menu, F.text.in_({BTN_C_ORDERS, BTN_A_ORDERS}))
    _r.callback_query.register(order_card, F.data.startswith("oc:"))
    _r.callback_query.register(order_reject_start, F.data.startswith("orj:"))
    _r.message.register(order_reject_reason, OrderForm.reason, NOT_MENU)


@ctrl_r.callback_query(F.data.startswith("ogv:"))
async def c_order_give(c: CallbackQuery, state: FSMContext):
    r = one("SELECT * FROM orders WHERE id=? AND status='new'", (int(c.data.split(":")[1]),))
    if not r:
        await safe_edit(c, "Bu zakas allaqachon ko'rib chiqilgan.")
        return
    if r["filial"] not in FILIALS:
        await safe_edit(c, "❌ Filial yopilgan.")
        return
    await fresh(state, action="give", filial=r["filial"], level_id=r["level_id"], order_id=r["id"])
    await state.set_state(Form.qty)
    await c.message.answer(f"🚚 Zakas #{r['id']}: {r['book_name']} / {r['level_name']} → {r['filial']}\n"
                           f"Zakas qilingan: {r['qty']} ta. Nechta berasiz? (hammasi uchun {r['qty']} yozing)")


def mark_order_done(t: Tx, order_id, qty, uname):
    r = t.one("SELECT * FROM orders WHERE id=? AND status='new'", (order_id,))
    if not r:
        return None
    note = "" if qty == int(r["qty"]) else f"{qty} ta berildi (zakas {r['qty']} ta)"
    t.run("UPDATE orders SET status='done', given_qty=?, note=?, done_dt=?, done_by=? WHERE id=?",
          (qty, note, now(), uname, order_id))
    return t.one("SELECT * FROM orders WHERE id=?", (order_id,))


# =====================================================================
# 🔑 Filial login/parollarini ko'rish (nazoratchi va rahbar) — v10
# =====================================================================
SECRET_TTL = 60  # parol ko'rsatilgan xabar shuncha soniyadan keyin chatdan o'chiriladi
PWD_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


async def delete_later(bot: Bot, chat_id: int, message_id: int, seconds: int = SECRET_TTL):
    await asyncio.sleep(seconds)
    try:
        await bot.delete_message(chat_id, message_id)
    except Exception:
        pass


def secret_log_add(uid, uname, role, filial, action):
    execute("INSERT INTO secret_log(dt, user_id, user_name, role, filial, action) VALUES(?,?,?,?,?,?)",
            (now(), uid, uname, role, filial, action))
    log.info("Maxfiy ma'lumot: %s user_id=%s filial=%s", action, uid, filial)


def save_filial_password(filial: str, login: str, pwd: str):
    salt = secrets.token_hex(16)
    execute("INSERT INTO filial_accounts(filial, login, pwd_hash, salt, pwd_enc, dt) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(filial) DO UPDATE SET login=excluded.login, pwd_hash=excluded.pwd_hash, "
            "salt=excluded.salt, pwd_enc=excluded.pwd_enc, dt=excluded.dt",
            (filial, login, hash_password(pwd, salt), salt, seal(pwd), now()))
    logout_filial(filial)


def logins_list_markup(role: Optional[str] = None):
    accs = {r["filial"]: r["login"] for r in rows("SELECT filial, login FROM filial_accounts")}
    top = [("➕ Yangi filial va login yaratish", "afn")] if role == ROLE_CTRL else []
    return kb(top + [(f"{f} — {'👤 ' + accs[f] if f in accs else '❌ login yo‘q'}", f"lg:{FILIAL_IDS[f]}")
               for f in FILIALS if f in FILIAL_IDS])


@ctrl_r.message(F.text == BTN_C_LOGINS)
async def c_logins(m: Message, state: FSMContext):
    await state.clear()
    if not FILIALS:
        await m.answer("Filiallar yo'q.", reply_markup=ctrl_kb())
        return
    await m.answer(f"🔑 Filial login va parollari.\nFilialni tanlang. Parol {SECRET_TTL} soniyadan keyin chatdan "
                   "o'chiriladi, uni hech kimga ko'rsatmang.\nYangi filial ochish uchun «➕ Yangi filial va login yaratish» ni bosing.",
                   reply_markup=logins_list_markup(ROLE_CTRL))


def _filial_by_id(data: str) -> Optional[str]:
    try:
        fid = int(data.split(":")[1])
    except (ValueError, IndexError):
        return None
    return next((f for f, i in FILIAL_IDS.items() if i == fid and f in FILIALS), None)


async def send_secret(c: CallbackQuery, bot: Bot, filial: str, login: str, pwd: Optional[str], head: str = "",
                      role: Optional[str] = None):
    import html as _html
    if pwd:
        p = f"<tg-spoiler><code>{_html.escape(pwd)}</code></tg-spoiler>"
    else:
        p = "ko'rib bo'lmaydi (eski usulda saqlangan). «🔄 Yangi parol berish» ni bosing."
    text = (f"{head}🏢 {_html.escape(filial)}\n👤 Login: <code>{_html.escape(login)}</code>\n🔒 Parol: {p}\n\n"
            f"⏳ Bu xabar {SECRET_TTL} soniyadan keyin o'chiriladi.")
    fid = FILIAL_IDS.get(filial)
    btns = [("🔄 Yangi parol berish", f"lgn:{fid}")]
    if role == ROLE_CTRL:
        btns.append(("✏️ Login/parolni o'zim yozaman", f"afl:{fid}"))
    msg = await c.message.answer(text, parse_mode="HTML", reply_markup=kb(btns))
    if msg:
        asyncio.create_task(delete_later(bot, msg.chat.id, msg.message_id))


async def login_show(c: CallbackQuery, bot: Bot, role: Optional[str]):
    f = _filial_by_id(c.data)
    if not f:
        await c.message.answer("Filial topilmadi.")
        return
    acc = one("SELECT login, pwd_enc FROM filial_accounts WHERE filial=?", (f,))
    if not acc:
        btns = [("➕ Avtomatik login va parol", f"lgn:{FILIAL_IDS[f]}")]
        if role == ROLE_CTRL:
            btns.append(("✏️ Login/parolni o'zim yozaman", f"afl:{FILIAL_IDS[f]}"))
        await c.message.answer(f"❌ {f} filialiga hali login berilmagan.", reply_markup=kb(btns))
        return
    secret_log_add(c.from_user.id, user_name(c), role, f, "parolni ko'rdi")
    await send_secret(c, bot, f, acc["login"], unseal(acc["pwd_enc"]), role=role)


async def login_new_ask(c: CallbackQuery):
    f = _filial_by_id(c.data)
    if not f:
        return
    await c.message.answer(f"🔄 {f} uchun yangi parol yaratilsinmi?\nEski parol ishlamay qoladi va filialdagi xodimlar "
                           "tizimdan chiqariladi.",
                           reply_markup=kb([("✅ Ha, yangi parol", f"lgy:{FILIAL_IDS[f]}"), ("❌ Yo'q", "lgx")], 2))


async def login_new_cancel(c: CallbackQuery):
    await safe_edit(c, "Bekor qilindi.")


async def login_new_do(c: CallbackQuery, bot: Bot, role: Optional[str]):
    f = _filial_by_id(c.data)
    if not f:
        return
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    acc = one("SELECT login FROM filial_accounts WHERE filial=?", (f,))
    login = acc["login"] if acc else f"filial{FILIAL_IDS[f]}"
    if not acc and one("SELECT 1 AS v FROM filial_accounts WHERE login=?", (login,)):
        login += secrets.choice(PWD_ALPHABET) * 2
    pwd = "".join(secrets.choice(PWD_ALPHABET) for _ in range(8))
    save_filial_password(f, login, pwd)
    who = user_name(c)
    secret_log_add(c.from_user.id, who, role, f, "yangi parol berdi" if acc else "login va parol berdi")
    await send_secret(c, bot, f, login, pwd, "✅ Yangi parol saqlandi. Filial xodimlari qayta kirishi kerak.\n\n", role=role)
    await notify_role(bot, ROLE_BOSS, f"🔑 {who} ({ROLE_NAMES.get(role, '')}) {f} filialiga "
                                      f"{'yangi parol' if acc else 'login va parol'} berdi.", exclude=c.from_user.id)


for _r in (ctrl_r, boss_r):
    _r.callback_query.register(login_show, F.data.startswith("lg:"))
    _r.callback_query.register(login_new_ask, F.data.startswith("lgn:"))
    _r.callback_query.register(login_new_do, F.data.startswith("lgy:"))
    _r.callback_query.register(login_new_cancel, F.data == "lgx")


# =====================================================================
# ✏️ Sotuvdagi xatoni to'g'rilash: nazoratchi tuzatadi -> hamma joyda yangilanadi, rahbarga xabar — v10
# =====================================================================
FIX_FIELDS = {"book": "📚 Kitob", "qty": "🔢 Soni", "sum": "💰 Summa"}
FIX_STATUS_UZ = {"new": "🕓 Kutilmoqda", "done": "✅ Tuzatildi", "rejected": "❌ Rad etildi"}


def fix_val_text(t: Tx, field: str, v) -> str:
    if v is None or v == "":
        return "—"
    if field == "book":
        lev = level_info(t, int(v))
        return f"{lev['book_name']} / {lev['name']}" if lev else f"#{v}"
    if field == "qty":
        return f"{int(v)} ta"
    return fmt_money(v)


def sale_old_val(r, field):
    return {"book": r["level_id"], "qty": r["qty"], "sum": _num(r["total"])}[field]


def fixable_sale(t: Tx, sid, filial=None):
    r = t.one("SELECT * FROM filial_sales WHERE id=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0 "
              "AND COALESCE(kind,'sale')='sale'", (sid,))
    if not r or (filial and r["filial"] != filial):
        return None
    if t.val("SELECT COUNT(*) AS v FROM filial_sales WHERE ref_id=?", (sid,)):
        return None  # admin qisman bekor qilgan — bunday sotuvni admin to'g'rilaydi
    return r


def sale_line(r) -> str:
    return f"{fmt_dt(r['dt'])} · {r['book_name']} / {r['level_name']} · {int(r['qty'])} ta · {fmt_money(r['total'])}"


def fix_line(t: Tx, q) -> str:
    final = q["final_val"] if q["status"] == "done" else q["new_val"]
    s = (f"#{q['id']} {q['filial']} · {FIX_FIELDS.get(q['field'], q['field'])}: "
         f"{fix_val_text(t, q['field'], q['old_val'])} → {fix_val_text(t, q['field'], final)}")
    return s + f"\n   Sotuv: {q['sale_text']}"


def apply_sale_fix(t: Tx, qid: int, value: str, uid, uname):
    """Sotuvni hamma joyda tuzatadi: eski yozuvga teskari yozuv (o'sha sanada), keyin to'g'ri sotuv (o'sha sanada)."""
    q = t.one("SELECT * FROM sale_fixes WHERE id=? AND status='new'", (qid,))
    if not q:
        raise UserError("Bu so'rov allaqachon ko'rib chiqilgan.")
    r = fixable_sale(t, q["sale_id"])
    if not r:
        raise UserError("❌ Sotuv bekor qilingan yoki o'zgargan. So'rovni rad eting.")
    field, f, lid, qty = q["field"], r["filial"], r["level_id"], int(r["qty"])
    new_lid, new_qty, new_total = lid, qty, None
    if field == "book":
        new_lid = int(value)
        if not level_info(t, new_lid):
            raise UserError("❌ Kitob topilmadi.")
    elif field == "qty":
        new_qty = int(value)
    else:
        new_total = round(float(value), 2)
    old_txt, new_txt = fix_val_text(t, field, sale_old_val(r, field)), fix_val_text(t, field, value)
    note = f"Tuzatish #{qid}: {FIX_FIELDS[field].split(' ', 1)[1]} {old_txt} → {new_txt} ({now()[:16]}, {uname})"
    # 1) eski sotuvni qaytarish (kitob filial omboriga, partiyalarga)
    add_filial(t, f, lid, qty)
    lots_restore(t, "sale", r["id"], f, lid, qty, _num(r["price"]))
    insert_reversal(t, "filial_sales", r, uid, uname, kind="fix", dt=r["dt"], note=note)
    # 2) to'g'ri sotuv
    lev = level_info(t, new_lid)
    if t.run("UPDATE filial_stock SET qty=qty-? WHERE filial=? AND level_id=? AND qty>=?",
             (new_qty, f, new_lid, new_qty)).rowcount != 1:
        raise UserError(f"❌ Filialda yetarli kitob yo'q: {lev['book_name']} / {lev['name']} — "
                        f"{filial_qty(t, f, new_lid)} ta bor.")
    sid = t.insert("INSERT INTO filial_sales(dt,filial,level_id,book_name,level_name,qty,price,total,user_id,user_name,kind,note) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (r["dt"], f, new_lid, lev["book_name"], lev["name"], new_qty, 0, 0,
                                                       r["user_id"], r["user_name"], "sale",
                                                       f"Tuzatilgan sotuv (S-{r['id']} o'rniga, #{qid})"))
    value_lots = lots_take(t, "sale", sid, f, new_lid, new_qty)
    total = new_total if new_total is not None else value_lots
    t.run("UPDATE filial_sales SET price=?, total=? WHERE id=?", (round(total / new_qty, 2), total, sid))
    t.run("UPDATE sale_fixes SET status='done', final_val=?, new_sale_id=?, done_dt=?, done_by=? WHERE id=?",
          (str(value), sid, now(), uname, qid))
    q = t.one("SELECT * FROM sale_fixes WHERE id=?", (qid,))
    return q, fix_line(t, q)


# ---------- Nazoratchi: sotuvni tuzatish (v10.1 — filialda emas, nazoratchida) ----------
def fix_sales_markup(filial):
    since = (now_dt() - timedelta(days=FIX_DAYS)).strftime("%Y-%m-%d")
    data = rows("SELECT * FROM filial_sales s WHERE filial=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0 "
                "AND COALESCE(kind,'sale')='sale' AND dt>=? AND NOT EXISTS (SELECT 1 FROM filial_sales x WHERE x.ref_id=s.id) "
                "ORDER BY id DESC LIMIT 20", (filial, since))
    return kb([(sale_line(r), f"cfs:{r['id']}") for r in data] + [("❌ Bekor qilish", "cfx")]) if data else None


@ctrl_r.message(F.text == BTN_C_FIX)
async def c_fix_start(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("✏️ Xatoni to'g'rilash\nQaysi filialning sotuvida xato bor?",
                   reply_markup=kb([(f, f"cff:{FILIAL_IDS[f]}") for f in FILIALS if f in FILIAL_IDS] +
                                   [("❌ Bekor qilish", "cfx")], 2))


@ctrl_r.callback_query(F.data == "cfx")
async def c_fix_cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(c, "Bekor qilindi.")


@ctrl_r.callback_query(F.data.startswith("cff:"))
async def c_fix_filial(c: CallbackQuery, state: FSMContext):
    f = _filial_by_id(c.data)
    if not f:
        await safe_edit(c, "Filial topilmadi.")
        return
    markup = fix_sales_markup(f)
    if not markup:
        await safe_edit(c, f"{f}: oxirgi {FIX_DAYS} kunda tuzatiladigan sotuv yo'q.")
        return
    await safe_edit(c, f"🏢 {f}\nQaysi sotuv noto'g'ri kiritilgan?", reply_markup=markup)


@ctrl_r.callback_query(F.data.startswith("cfs:"))
async def c_fix_sale(c: CallbackQuery, state: FSMContext):
    with tx() as t:
        r = fixable_sale(t, int(c.data.split(":")[1]))
    if not r:
        await safe_edit(c, "Bu sotuvni o'zgartirib bo'lmaydi (bekor qilingan yoki o'zgargan).")
        return
    await fresh(state, fix_sid=r["id"])
    await safe_edit(c, f"🏢 {r['filial']}\n🧾 {sale_line(r)}\n\nNima noto'g'ri?",
                    reply_markup=kb([(t_, f"cfk:{k}") for k, t_ in FIX_FIELDS.items()] + [("❌ Bekor qilish", "cfx")], 3))


@ctrl_r.callback_query(F.data.startswith("cfk:"))
async def c_fix_field(c: CallbackQuery, state: FSMContext):
    field = c.data.split(":")[1]
    d = await state.get_data()
    with tx() as t:
        r = fixable_sale(t, d.get("fix_sid") or 0)
    if field not in FIX_FIELDS or not r:
        await safe_edit(c, "Bu tugma eskirgan. Qaytadan boshlang.")
        return
    await state.update_data(fix_field=field)
    if field == "book":
        data = rows("SELECT l.id, b.name AS book, l.name AS level, s.qty FROM filial_stock s JOIN levels l ON l.id=s.level_id "
                    "JOIN books b ON b.id=l.book_id WHERE s.filial=? AND s.qty>0 AND l.id<>? ORDER BY b.name, l.name",
                    (r["filial"], r["level_id"]))
        if not data:
            await safe_edit(c, "Filialda boshqa kitob yo'q.")
            return
        await safe_edit(c, f"Hozir: {r['book_name']} / {r['level_name']}\nAslida qaysi kitob sotilgan?",
                        reply_markup=kb([(f"{x['book']} / {x['level']} — {x['qty']} ta", f"cfb:{x['id']}") for x in data] +
                                        [("❌ Bekor qilish", "cfx")]))
        return
    await state.set_state(FixForm.c_val)
    cur = f"{int(r['qty'])} ta" if field == "qty" else fmt_money(r["total"])
    await safe_edit(c, f"Hozir: {cur}\nTo'g'ri {'sonini' if field == 'qty' else 'summani'} yozing:")


async def c_fix_preview(state: FSMContext, value):
    """(matn, holat): holat 'ok' — tasdiqlash so'raladi, 'retry' — qayta yozsin, None — tugadi."""
    d = await state.get_data()
    with tx() as t:
        r = fixable_sale(t, d.get("fix_sid") or 0)
        if not r or d.get("fix_field") not in FIX_FIELDS:
            return "Sotuv topilmadi yoki o'zgargan.", None
        field = d["fix_field"]
        old = sale_old_val(r, field)
        if field == "book" and int(value) == int(old) or field != "book" and float(value) == float(old):
            return "Bu qiymat hozirgisi bilan bir xil. Boshqa qiymat yozing.", "retry"
        left = filial_qty(t, r["filial"], r["level_id"])
        if field == "qty" and int(value) > int(r["qty"]) + left:
            return f"❌ Filialda yetarli kitob yo'q (sotuvda {r['qty']} ta + qoldiq {left} ta). Boshqa son yozing.", "retry"
        txt = (f"Tuzatilsinmi?\n\n🏢 {r['filial']}\n🧾 {sale_line(r)}\n{FIX_FIELDS[field]}: "
               f"{fix_val_text(t, field, old)} → {fix_val_text(t, field, value)}\n\n"
               "Ombor, sotuvlar tarixi va hisobotlar avtomatik yangilanadi.")
    await state.set_state(None)
    await state.update_data(fix_val=str(value))
    return txt, "ok"


FIX_CONFIRM_KB = [("✅ Tuzatish", "cfok"), ("❌ Bekor qilish", "cfx")]


@ctrl_r.message(FixForm.c_val, NOT_MENU)
async def c_fix_value(m: Message, state: FSMContext):
    d = await state.get_data()
    if d.get("fix_field") == "qty":
        v = parse_qty(m.text)
        if v is None or v > 10000:
            await m.answer("Faqat 0 dan katta butun son yozing.")
            return
    else:
        try:
            v = parse_money(m.text)
        except ValueError:
            v = 0
        if v <= 0 or v > MAX_MONEY:
            await m.answer("Summani raqam bilan yozing, masalan: 150000")
            return
    txt, st = await c_fix_preview(state, v)
    if st == "retry":
        await m.answer(txt)
    elif st == "ok":
        await m.answer(txt, reply_markup=kb(FIX_CONFIRM_KB, 2))
    else:
        await state.clear()
        await m.answer(txt, reply_markup=ctrl_kb())


@ctrl_r.callback_query(F.data.startswith("cfb:"))
async def c_fix_book(c: CallbackQuery, state: FSMContext):
    if (await state.get_data()).get("fix_field") != "book":
        await safe_edit(c, "Bu tugma eskirgan.")
        return
    txt, st = await c_fix_preview(state, int(c.data.split(":")[1]))
    await safe_edit(c, txt, reply_markup=kb(FIX_CONFIRM_KB, 2) if st == "ok" else None)


@ctrl_r.callback_query(F.data == "cfok")
async def c_fix_apply(c: CallbackQuery, state: FSMContext, bot: Bot):
    d = await state.get_data()
    await state.clear()
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    if not d.get("fix_sid") or d.get("fix_field") not in FIX_FIELDS or d.get("fix_val") is None:
        await c.message.answer("Bu tugma eskirgan.", reply_markup=ctrl_kb())
        return
    field, value = d["fix_field"], d["fix_val"]
    if field == "qty":
        value = str(int(float(value)))
    uname = user_name(c)
    try:
        with tx() as t:
            r = fixable_sale(t, d["fix_sid"])
            if not r:
                raise UserError("❌ Sotuv bekor qilingan yoki o'zgargan.")
            qid = t.insert("INSERT INTO sale_fixes(dt,filial,sale_id,sale_text,field,old_val,new_val,status,user_id,user_name) "
                           "VALUES(?,?,?,?,?,?,?,?,?,?)", (now(), r["filial"], r["id"], sale_line(r), field,
                                                           str(sale_old_val(r, field)), value, "new", c.from_user.id, uname))
            q, line = apply_sale_fix(t, qid, value, c.from_user.id, uname)
    except UserError as e:
        await c.message.answer(e.text, reply_markup=ctrl_kb())
        return
    await c.message.answer(f"✅ Tuzatildi. Ombor, sotuvlar tarixi va hisobotlar avtomatik yangilandi.\n{line}",
                           reply_markup=ctrl_kb())
    await notify_filial(bot, q["filial"], f"ℹ️ Nazoratchi sotuvingizdagi xatoni tuzatdi:\n{line}")
    await notify_role(bot, ROLE_BOSS, f"✏️ To'g'rilandi!\n{line}\n👮 Tuzatdi: {q['done_by']} ({fmt_dt(q['done_dt'])})")


# =====================================================================
# 🧾 Chiqim / 📥 Kirim hisobotlari (rahbar bergan Excel shablonlari bo'yicha) — v10.1
# =====================================================================
FORM_PERIODS = {"d": "Bugun", "y": "Kecha", "m": "Shu oy", "p": "O'tgan oy"}


def form_prefix(code: str) -> str:
    if code == "y":
        return (now_dt() - timedelta(days=1)).strftime("%Y-%m-%d")
    return today_prefix() if code == "d" else akt_prefix(code)


def period_bounds(prefix: str):
    """'YYYY-MM-DD' yoki 'YYYY-MM' -> (boshlanish, keyingi davr boshlanishi) matn ko'rinishida."""
    if len(prefix) == 10:
        d = datetime.strptime(prefix, "%Y-%m-%d")
        nxt = d + timedelta(days=1)
    else:
        d = datetime.strptime(prefix + "-01", "%Y-%m-%d")
        nxt = (d + timedelta(days=32)).replace(day=1)
    return d.strftime("%Y-%m-%d"), nxt.strftime("%Y-%m-%d")


def period_title(prefix: str) -> str:
    if len(prefix) == 10:
        return f"{prefix[8:10]}.{prefix[5:7]}.{prefix[:4]}"
    month = dict(MONTHS_UZ).get(int(prefix[5:7]), prefix[5:7])
    return f"{prefix[:4]}-yil {month}"


def _levels_grouped(t: Tx):
    data = t.all("SELECT l.id, l.name AS level, b.name AS book, l.buy_price, l.sell_price FROM levels l "
                 "JOIN books b ON b.id=l.book_id WHERE COALESCE(l.archived,0)=0 AND COALESCE(b.archived,0)=0 "
                 "ORDER BY b.id, l.id")
    groups = {}
    for r in data:
        groups.setdefault(r["book"], []).append(r)
    return groups


def _form_sheet(wb, title, heading, date_text, headers, widths, groups, row_fn, total_cols, money_cols, footer):
    """Shablon ko'rinishidagi varaq: sarlavha, sana, jadval (fan birlashtirilgan katakda), JAMI, imzo qatorlari."""
    ws = wb.create_sheet(title[:31])
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ncol = len(headers)
    last = chr(64 + ncol)
    ws.merge_cells(f"A1:{last}1")
    ws["A1"] = heading
    ws["A1"].font = Font(bold=True, size=14)
    ws["A1"].alignment = Alignment(horizontal="center")
    ws.merge_cells(f"A2:{last}2")
    ws["A2"] = f"SANA: {date_text}"
    ws["A2"].font = Font(bold=True)
    ws["A2"].alignment = Alignment(horizontal="center")
    for i, (h, w) in enumerate(zip(headers, widths), 1):
        cell = ws.cell(row=4, column=i, value=h)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9E1F2")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        ws.column_dimensions[chr(64 + i)].width = w
    ws.row_dimensions[4].height = 44
    row, n, sums = 5, 0, {c: 0 for c in total_cols}
    for book, levels in groups.items():
        start = row
        for lev in levels:
            n += 1
            vals = row_fn(lev)
            ws.cell(row=row, column=1, value=n)
            ws.cell(row=row, column=2, value=book.upper())
            ws.cell(row=row, column=3, value=lev["level"].upper())
            for j, v in enumerate(vals, 4):
                ws.cell(row=row, column=j, value=v if v not in (0, None) else None)
                if j in total_cols and isinstance(v, (int, float)):
                    sums[j] += v
            for j in range(1, ncol + 1):
                c = ws.cell(row=row, column=j)
                c.border = border
                c.alignment = Alignment(vertical="center", wrap_text=j <= 3)
                if j in money_cols:
                    c.number_format = MONEY_FORMAT
            row += 1
        if row - start > 1:
            ws.merge_cells(start_row=start, start_column=2, end_row=row - 1, end_column=2)
        ws.cell(row=start, column=2).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.cell(row=row, column=3, value="JAMI:").font = Font(bold=True)
    for j in range(1, ncol + 1):
        c = ws.cell(row=row, column=j)
        c.border = border
        if j in sums:
            c.value = sums[j]
            c.font = Font(bold=True)
            if j in money_cols:
                c.number_format = MONEY_FORMAT
    row += 3
    for line in footer:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncol)
        ws.cell(row=row, column=1, value=line)
        row += 2
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True  # chop etganda bitta varaq kengligiga sig'sin
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = ws.page_margins.right = 0.3
    return ws


def build_chiqim_report(prefix: str):
    """CHIQIM: SOTILGAN KITOBLAR HISOBOTI — umumiy varaq va har bir filial uchun alohida varaq."""
    start, end = period_bounds(prefix)
    month_start = prefix[:7] + "-01"
    wb = Workbook()
    wb.remove(wb.active)
    headers = ["T/R", "FAN", "DARAJASI", "OMBORDA BOR", "NARXI", "SOTILDI SONI", "JAMI SONI (oy boshidan)",
               "SUMMASI", "OMBORDA QOLDI"]
    widths = [5, 13, 25, 10, 13, 9, 11, 15, 10]
    footer = ["TOPSHIRILGAN SANASI: ______________________________",
              "QABUL QILGAN MA'SUL SHAXS F.I.SH: ______________________________   IMZOSI: __________",
              "TOPSHIRGAN MA'SUL SHAXS F.I.SH: ______________________________   IMZOSI: __________"]

    with tx() as t:
        groups = _levels_grouped(t)

        def stats(filial):
            fw, fa = ("filial=? AND ", (filial,)) if filial else ("", ())

            def s(sql, args):
                return {r["level_id"]: (int(r["q"] or 0), _num(r["s"])) for r in t.all(sql, args)}
            now_q = s("SELECT level_id, SUM(qty) AS q, 0 AS s FROM filial_stock WHERE " + fw + "1=1 GROUP BY level_id", fa)
            got_after = s("SELECT level_id, SUM(qty) AS q, 0 AS s FROM book_gives WHERE " + fw + "dt>=? GROUP BY level_id",
                          fa + (end,))
            sold_after = s("SELECT level_id, SUM(qty) AS q, 0 AS s FROM filial_sales WHERE " + fw + "dt>=? GROUP BY level_id",
                           fa + (end,))
            sold_in = s("SELECT level_id, SUM(qty) AS q, SUM(total) AS s FROM filial_sales WHERE " + fw + "dt>=? AND dt<? "
                        "GROUP BY level_id", fa + (start, end))
            sold_month = s("SELECT level_id, SUM(qty) AS q, 0 AS s FROM filial_sales WHERE " + fw + "dt>=? AND dt<? "
                           "GROUP BY level_id", fa + (month_start, end))
            z = (0, 0)

            def row_fn(lev):
                i = lev["id"]
                left = now_q.get(i, z)[0] - got_after.get(i, z)[0] + sold_after.get(i, z)[0]  # davr oxiridagi qoldiq
                sold, summa = sold_in.get(i, z)
                bor = left + sold  # davr davomida bor bo'lgan (boshidagi + kelgan)
                price = round(summa / sold) if sold else _num(lev["sell_price"])
                return [bor, price, sold, sold_month.get(i, z)[0], summa, left]
            return row_fn

        row_fn = stats(None)
        _form_sheet(wb, "Jami (hamma filiallar)", "CHIQIM: SOTILGAN KITOBLAR HISOBOTI — HAMMA FILIALLAR",
                    period_title(prefix), headers, widths, groups, row_fn, (4, 6, 7, 8, 9), (5, 8), footer)
        for f in FILIALS:
            row_fn = stats(f)
            _form_sheet(wb, f, f"CHIQIM: SOTILGAN KITOBLAR HISOBOTI — {f}", period_title(prefix), headers, widths, groups,
                        row_fn, (4, 6, 7, 8, 9), (5, 8), footer)
    buf = io.BytesIO()
    wb.save(buf)
    return f"chiqim_sotilgan_kitoblar_{prefix}.xlsx", buf.getvalue()


def build_kirim_report(prefix: str):
    """KIRIM: KITOB SOTIB OLINDI — markaziy omborga kirim (bekor qilinganlari ayrilgan)."""
    start, end = period_bounds(prefix)
    wb = Workbook()
    wb.remove(wb.active)
    with tx() as t:
        groups = _levels_grouped(t)
        qty = {r["level_id"]: int(r["q"] or 0) for r in t.all(
            "SELECT level_id, SUM(qty) AS q FROM stock_ins WHERE dt>=? AND dt<? GROUP BY level_id", (start, end))}
        notes = {}
        for r in t.all("SELECT level_id, note FROM stock_ins WHERE dt>=? AND dt<? AND note IS NOT NULL AND note<>''",
                       (start, end)):
            notes.setdefault(r["level_id"], []).append(r["note"])

    def row_fn(lev):
        q = qty.get(lev["id"], 0)
        price = _num(lev["buy_price"])
        return [price if q else None, q, q * price, "; ".join(notes.get(lev["id"], []))[:200] or None]

    _form_sheet(wb, "Kirim", "KIRIM: KITOB SOTIB OLINDI", period_title(prefix),
                ["№", "FAN", "DARAJA", "1 DONA SUMMASI", "SONI", "JAMI SUMMASI", "IZOH"], [5, 13, 25, 14, 8, 16, 22],
                groups, row_fn, (5, 6), (4, 6),
                ["KITOB OLIB KELGAN MAS'UL SHAXS F.I.SH: ______________________________   IMZO: __________",
                 "QABUL QILGAN MAS'UL SHAXS F.I.SH: ______________________________   IMZO: __________"])
    buf = io.BytesIO()
    wb.save(buf)
    total = sum(qty.values())
    return f"kirim_sotib_olingan_kitoblar_{prefix}.xlsx", buf.getvalue(), total


async def forms_menu(m: Message, state: FSMContext):
    await state.clear()
    kind = "chiqim" if m.text == BTN_XLS_CHIQIM else "kirim"
    await m.answer(f"{m.text} — qaysi davr uchun?",
                   reply_markup=kb([(f"📅 {v}", f"rf:{kind}:{k}") for k, v in FORM_PERIODS.items()], 2))


async def forms_send(c: CallbackQuery):
    try:
        _, kind, code = c.data.split(":")
    except ValueError:
        return
    if code not in FORM_PERIODS or kind not in ("chiqim", "kirim"):
        return
    prefix = form_prefix(code)
    if kind == "chiqim":
        name, data = build_chiqim_report(prefix)
        cap = f"🧾 Chiqim: sotilgan kitoblar hisoboti ({period_title(prefix)}). Birinchi varaq — hamma filiallar."
    else:
        name, data, _ = build_kirim_report(prefix)
        cap = f"📥 Kirim: sotib olingan kitoblar ({period_title(prefix)})."
    await c.message.answer_document(BufferedInputFile(data, filename=name), caption=cap)


for _r in (ctrl_r, boss_r):
    _r.message.register(forms_menu, F.text.in_({BTN_XLS_CHIQIM, BTN_XLS_KIRIM}))
    _r.callback_query.register(forms_send, F.data.startswith("rf:"))


def ctrl_chat_ids():
    return {r["user_id"] for r in rows("SELECT user_id FROM auth_sessions WHERE role=?", (ROLE_CTRL,)) if get_session(r["user_id"])}


async def job_daily_forms(bot: Bot):
    """Har kuni: chiqim (sotilgan kitoblar) hisoboti, kirim bo'lgan bo'lsa — kirim hisoboti. Rahbar va nazoratchilarga."""
    tp = today_prefix()
    extra = ctrl_chat_ids()
    await deliver_report(bot, "chiqim", None, build_chiqim_report(tp), extra_chats=extra)
    name, data, total = build_kirim_report(tp)
    if total:
        await deliver_report(bot, "kirim", None, (name, data), extra_chats=extra)


# =====================================================================
# ❎ Nazoratchi: amalni bekor qilish (filial tanlanadi -> amal -> tasdiqlash) — v10
# =====================================================================
UNDO_LABEL = {"give": "🚚 Filialga sotildi", "sale": "🛍 O'quvchiga sotildi", "pay": "💳 Qarz to'lovi"}


def undo_candidates(filial):
    """Filialning bekor qilinmagan oxirgi amallari: [(op, id, dt, matn)] — yangilari birinchi."""
    out = []
    with tx() as t:
        for r in t.all("SELECT * FROM book_gives WHERE filial=? AND kind='give' AND ref_id IS NULL "
                       "AND COALESCE(cancelled,0)=0 ORDER BY id DESC LIMIT 10", (filial,)):
            q = remaining_qty(t, "book_gives", r)
            if q > 0:
                out.append(("give", r["id"], r["dt"], f"{r['book_name']}/{r['level_name']} · {q} ta · "
                                                      f"{fmt_money(q * _num(r['price']))}"))
        for r in t.all("SELECT * FROM filial_sales WHERE filial=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0 "
                       "ORDER BY id DESC LIMIT 10", (filial,)):
            q = remaining_qty(t, "filial_sales", r)
            if q > 0:
                out.append(("sale", r["id"], r["dt"], f"{r['book_name']}/{r['level_name']} · {q} ta"))
        for r in t.all("SELECT * FROM filial_payments WHERE filial=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0 "
                       "ORDER BY id DESC LIMIT 10", (filial,)):
            out.append(("pay", r["id"], r["dt"], fmt_money(pay_effective(t, r["id"]))))
    out.sort(key=lambda x: str(x[2]), reverse=True)
    return out[:15]


@ctrl_r.message(F.text == BTN_C_UNDO)
async def c_undo(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("❎ Amalni bekor qilish\nQaysi filialdan bekor qilinsin?",
                   reply_markup=kb([(f, f"cu:{FILIAL_IDS[f]}") for f in FILIALS if f in FILIAL_IDS] +
                                   [("❌ Yopish", "cux")], 2))


@ctrl_r.callback_query(F.data == "cux")
async def c_undo_close(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(c, "Hech narsa o'zgarmadi.")


@ctrl_r.callback_query(F.data.startswith("cu:"))
async def c_undo_filial(c: CallbackQuery, state: FSMContext):
    f = _filial_by_id(c.data)
    if not f:
        await safe_edit(c, "Filial topilmadi.")
        return
    items = undo_candidates(f)
    if not items:
        await safe_edit(c, f"{f}: bekor qilinadigan amal yo'q.")
        return
    await safe_edit(c, f"🏢 {f}\nQaysi amal bekor qilinsin? (eng yangilari tepada)",
                    reply_markup=kb([(f"{UNDO_LABEL[op]} · {fmt_dt(dt)[:10]} · {txt}", f"cuo:{op}:{rid}")
                                     for op, rid, dt, txt in items] + [("❌ Yopish", "cux")]))


@ctrl_r.callback_query(F.data.startswith("cuo:"))
async def c_undo_pick(c: CallbackQuery, state: FSMContext):
    try:
        _, op, rid = c.data.split(":")
        rid = int(rid)
    except ValueError:
        return
    if op not in UNDO_LABEL:
        return
    table = ADMIN_TABLE[op]
    with tx() as t:
        r = t.one(f"SELECT * FROM {table} WHERE id=? AND ref_id IS NULL AND COALESCE(cancelled,0)=0", (rid,))
        if not r:
            await safe_edit(c, "Bu amal allaqachon bekor qilingan.")
            return
        if op == "pay":
            eff = pay_effective(t, rid)
            desc = (f"💳 {fmt_dt(r['dt'])} dagi {fmt_money(eff)} qarz to'lovi bekor qilinadi.\n"
                    f"Filial qarzi {fmt_money(eff)} ga ko'payadi.")
            qty = 0
        else:
            qty = remaining_qty(t, table, r)
            name = f"{r['book_name']} / {r['level_name']}, {qty} ta"
            if op == "sale":
                desc = (f"🛍 {fmt_dt(r['dt'])}: o'quvchiga sotilgan {name} bekor qilinadi.\n"
                        f"Kitob filial omboriga qaytadi, sotuv summasi ({fmt_money(r['total'])}) hisobotlardan ayriladi.")
            else:
                desc = (f"🚚 {fmt_dt(r['dt'])}: filialga sotilgan {name} bekor qilinadi.\n"
                        f"Kitob filialdan chiqib nazoratchi omboriga qaytadi, filial qarzi {fmt_money(qty * _num(r['price']))} ga kamayadi.")
    await fresh(state, op=op, rid=rid, qty=qty, mode="del", filial=r["filial"])
    await safe_edit(c, f"🏢 {r['filial']}\n{desc}\n\nBekor qilinsinmi?",
                    reply_markup=kb([("✅ Ha, bekor qilish", "cuy"), ("❌ Yo'q", "cux")], 2))


@ctrl_r.callback_query(F.data == "cuy")
async def c_undo_do(c: CallbackQuery, state: FSMContext, bot: Bot):
    d = await state.get_data()
    await state.clear()
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    if d.get("op") not in UNDO_LABEL or not d.get("rid"):
        await c.message.answer("Bu tugma eskirgan.", reply_markup=ctrl_kb())
        return
    uname = user_name(c)
    d["reason"] = f"Nazoratchi bekor qildi ({uname})"
    try:
        with tx() as t:
            msg, f, _ = admin_apply(t, d, c.from_user.id, uname)  # berish: kitob markaziy omborga, qarz kamayadi
            debt = filial_debt(t, f) if f else 0
    except UserError as e:
        await c.message.answer(e.text, reply_markup=ctrl_kb())
        return
    text = msg.replace("✅ ", "", 1).replace("Sabab: ", "")
    await c.message.answer(f"✅ Bekor qilindi.\n{text}\n💳 {f} qarzi: {debt_label(debt)}", reply_markup=ctrl_kb())
    if f:
        await notify_filial(bot, f, f"ℹ️ Nazoratchi amalni bekor qildi:\n{text}")
    await notify_role(bot, ROLE_BOSS, f"❎ Amal bekor qilindi\n{text}\n👮 {uname}")


# =====================================================================
# 🛡 Admin va nazoratchi: filial yaratish va login/parol qo'yish — v13/v14
# =====================================================================
def admin_filials_markup():
    accs = {r["filial"]: r["login"] for r in rows("SELECT filial, login FROM filial_accounts")}
    return kb([("➕ Yangi filial yaratish", "afn")] +
              [(f"{f} — {'👤 ' + accs[f] if f in accs else '❌ login yo‘q'}", f"afl:{FILIAL_IDS[f]}")
               for f in FILIALS if f in FILIAL_IDS])


@admin_r.message(F.text == BTN_A_FILIALS)
async def a_filials(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("🏢 Filiallar va loginlar\nYangi filial yarating yoki filialni tanlab login/parol qo'ying:",
                   reply_markup=admin_filials_markup())


async def a_filial_new(c: CallbackQuery, state: FSMContext):
    await fresh(state, af_mode="new")
    await state.set_state(AdminForm.fname)
    await c.message.answer("➕ Yangi filial nomini yozing (masalan: 14-Yunusobod):")


async def a_filial_name(m: Message, state: FSMContext):
    name = " ".join((m.text or "").split())
    err = filial_name_error(name, None)
    if err:
        await m.answer("❌ " + err)
        return
    await state.update_data(af_name=name)
    await state.set_state(AdminForm.flogin)
    await m.answer(f"🏢 {name}\nEndi shu filial uchun login yozing (masalan: yunusobod):")


async def a_filial_pick(c: CallbackQuery, state: FSMContext):
    f = _filial_by_id(c.data)
    if not f:
        await safe_edit(c, "Filial topilmadi.")
        return
    acc = one("SELECT login FROM filial_accounts WHERE filial=?", (f,))
    await fresh(state, af_mode="login", af_name=f)
    await state.set_state(AdminForm.flogin)
    await c.message.answer(f"🏢 {f}\nHozirgi login: {acc['login'] if acc else 'yo‘q'}\n\n"
                           "Yangi login yozing (eskisini qoldirish uchun o'shani yozing):")


async def a_filial_login(m: Message, state: FSMContext):
    login = (m.text or "").strip()
    if not (3 <= len(login) <= 50) or " " in login:
        await m.answer("Login 3–50 belgi bo'lsin va bo'sh joy bo'lmasin.")
        return
    d = await state.get_data()
    other = one("SELECT filial FROM filial_accounts WHERE login=? AND filial<>?", (login, d.get("af_name")))
    if other:
        await m.answer(f"❌ Bu login «{other['filial']}» filialiga berilgan. Boshqa login yozing.")
        return
    await state.update_data(af_login=login)
    await state.set_state(AdminForm.fpwd)
    await m.answer(f"Parol yozing (kamida {MIN_PASSWORD_LEN} belgi). Xabaringiz chatdan darhol o'chiriladi.\n"
                   "Avtomatik parol uchun «0» yozing.")


async def a_filial_pwd(m: Message, state: FSMContext, bot: Bot, role: Optional[str] = None):
    role = role or ROLE_ADMIN
    back = role_kb(role)
    pwd = (m.text or "").strip()
    try:
        await m.delete()  # parol chatda qolmasin
    except Exception:
        pass
    if pwd == "0":
        pwd = "".join(secrets.choice(PWD_ALPHABET) for _ in range(8))
    if len(pwd) < MIN_PASSWORD_LEN:
        await m.answer(f"Parol kamida {MIN_PASSWORD_LEN} belgi bo'lsin. Qaytadan yozing:")
        return
    d = await state.get_data()
    name, login = d.get("af_name"), d.get("af_login")
    await state.clear()
    if not name or not login:
        await m.answer("Amal eskirgan. Qaytadan boshlang.", reply_markup=back)
        return
    created = False
    try:
        if d.get("af_mode") == "new":
            err = filial_name_error(name, None)
            if err:
                await m.answer("❌ " + err, reply_markup=back)
                return
            execute("INSERT INTO filials(name, active, dt) VALUES(?,1,?)", (name, now()))
            reload_filials()
            created = True
        elif name not in FILIALS:
            await m.answer("Filial topilmadi.", reply_markup=back)
            return
        save_filial_password(name, login, pwd)
    except INTEGRITY_ERRORS:
        await m.answer("❌ Bu login yoki nom band. Qaytadan urinib ko'ring.", reply_markup=back)
        return
    who = user_name(m)
    secret_log_add(m.from_user.id, who, role, name, "filial yaratdi va login berdi" if created else "login/parol qo'ydi")
    import html as _html
    msg = await m.answer(
        f"✅ {'Filial yaratildi va login berildi' if created else 'Login va parol saqlandi'}.\n\n"
        f"🏢 {_html.escape(name)}\n👤 Login: <code>{_html.escape(login)}</code>\n"
        f"🔒 Parol: <tg-spoiler><code>{_html.escape(pwd)}</code></tg-spoiler>\n\n"
        f"Parolni filial xodimiga yetkazing. ⏳ Bu xabar {SECRET_TTL} soniyadan keyin o'chiriladi.",
        parse_mode="HTML", reply_markup=back)
    if msg:
        asyncio.create_task(delete_later(bot, msg.chat.id, msg.message_id))
    await notify_role(bot, ROLE_BOSS, f"🛡 {ROLE_NAMES.get(role, role)} ({who}): «{name}» " +
                      ("filiali yaratildi va login berildi." if created else "filialiga yangi login/parol qo'yildi."))


for _r in (admin_r, ctrl_r):
    _r.callback_query.register(a_filial_new, F.data == "afn")
    _r.callback_query.register(a_filial_pick, F.data.startswith("afl:"))
    _r.message.register(a_filial_name, AdminForm.fname, NOT_MENU)
    _r.message.register(a_filial_login, AdminForm.flogin, NOT_MENU)
    _r.message.register(a_filial_pwd, AdminForm.fpwd, NOT_MENU)


# =====================================================================
# Qolgan xabarlar
# =====================================================================
@fallback_r.message()
async def fallback(m: Message, state: FSMContext, role: Optional[str]):
    if not role:
        await state.clear()
        await m.answer("🔒 Avval tizimga kiring. Bo'limni tanlang:", reply_markup=main_kb())
    else:
        await m.answer("Tushunmadim yoki bu tugma sizning bo'limingiz uchun emas. Pastdagi menyudan tanlang.",
                       reply_markup=role_kb(role))


@fallback_r.callback_query()
async def fallback_cb(c: CallbackQuery, role: Optional[str]):
    await c.message.answer("Bu tugma eskirgan. Menyudan qaytadan tanlang." if role else "🔒 Avval tizimga kiring.",
                           reply_markup=role_kb(role))


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN .env ichida yozilmagan")
    if os.getenv("RAILWAY_ENVIRONMENT") and not USE_POSTGRES and os.getenv("ALLOW_SQLITE", "") != "1":
        # Railway'da SQLite fayli har qayta joylashda o'chadi — ma'lumot yo'qolmasligi uchun bot ishga tushmaydi
        raise RuntimeError("Railway'da DATABASE_URL yo'q! Variables'ga DATABASE_URL=${{Postgres.DATABASE_URL}} qo'shing. "
                           "(SQLite bu yerda har deployda o'chib ketadi.)")
    for name in ("BOT_TOKEN", "SECRET_KEY"):
        if not os.getenv(name):
            log.warning("%s sozlanmagan%s", name, " — filial parollari BOT_TOKEN dan hosil qilingan kalit bilan "
                        "shifrlanadi; SECRET_KEY qo'ying" if name == "SECRET_KEY" else "")
    log.info("Baza: %s", "PostgreSQL" if USE_POSTGRES else f"SQLite ({DB_PATH})")
    init_db()
    for role in (ROLE_CTRL, ROLE_BOSS, ROLE_ADMIN):  # jadvallar yaratilgandan keyin tekshiriladi
        if not role_configured(role):
            log.warning("%s uchun login/parol sozlanmagan — bu bo'limga kirib bo'lmaydi.", ROLE_NAMES[role])
    bot = Bot(BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    setup_dispatcher(dp)
    if OWNER_ID:
        try:
            await bot.send_message(OWNER_ID, "✅ Bot ishga tushdi. Rahbar bo'limiga login va parol bilan kiring.",
                                   reply_markup=main_kb())
        except Exception as e:
            log.warning("Egasiga xabar yuborilmadi (OWNER_ID=%s). Botga /start yozganmisiz? %s", OWNER_ID, e)
    asyncio.create_task(scheduler_loop(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
