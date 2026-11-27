#!/usr/bin/env python3
"""SQLite (bot.db) dagi hamma ma'lumotlarni PostgreSQL'ga ko'chiradi (Railway'ga o'tishda bir marta).

Ishlatish (Windows):
    py migrate_to_postgres.py "postgresql://postgres:PAROL@HOST:PORT/railway"
    py migrate_to_postgres.py "postgresql://..." --sqlite bot.db --force

- PostgreSQL manzili Railway → Postgres → Connect → «Public Network» (DATABASE_PUBLIC_URL) dan olinadi.
- Bot ishlab turgan bo'lsa, avval to'xtating (ko'chirish paytida yangi yozuvlar tushmasin).
- PostgreSQL'da allaqachon ma'lumot bo'lsa, skript to'xtaydi. --force bilan ular O'CHIRILIB, SQLite'dagisi yoziladi.
- .env dagi SECRET_KEY ni Railway Variables'ga ham xuddi shunday yozing, aks holda filial parollarini ko'rib bo'lmaydi
  (loginlar baribir ishlaydi).
"""
import argparse
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUSINESS = ("book_gives", "filial_sales", "filial_payments", "stock_ins", "orders")


def main():
    ap = argparse.ArgumentParser(description="SQLite -> PostgreSQL ko'chirish")
    ap.add_argument("database_url", nargs="?", default=os.getenv("DATABASE_URL", ""),
                    help="postgresql://user:parol@host:port/baza")
    ap.add_argument("--sqlite", default=os.getenv("SQLITE_PATH", str(HERE / "bot.db")), help="SQLite fayl (standart: bot.db)")
    ap.add_argument("--force", action="store_true", help="PostgreSQL'dagi mavjud ma'lumotlarni o'chirib yozish")
    a = ap.parse_args()
    if not a.database_url.startswith(("postgres://", "postgresql://")):
        sys.exit("❌ PostgreSQL manzilini bering: py migrate_to_postgres.py \"postgresql://...\"")
    src = Path(a.sqlite)
    if not src.exists():
        sys.exit(f"❌ SQLite fayl topilmadi: {src}")

    # main.py ni PostgreSQL rejimida yuklab, jadvallarni yaratamiz
    os.environ["DATABASE_URL"] = a.database_url
    os.environ.setdefault("BOT_TOKEN", "0:migrate")
    os.environ["SEED_CATALOG"] = "0"  # katalog SQLite'dan ko'chadi
    sys.path.insert(0, str(HERE))
    import main as M
    import psycopg2
    from psycopg2.extras import execute_values
    M.init_db()

    lite = sqlite3.connect(src)
    lite.row_factory = sqlite3.Row
    tables = [r[0] for r in lite.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    pg = psycopg2.connect(a.database_url)
    cur = pg.cursor()
    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
    pg_tables = {r[0] for r in cur.fetchall()}
    busy = []
    for t in BUSINESS:
        if t in pg_tables:
            cur.execute(f"SELECT COUNT(*) FROM {t}")
            if cur.fetchone()[0]:
                busy.append(t)
    if busy and not a.force:
        sys.exit(f"❌ PostgreSQL'da allaqachon ma'lumot bor ({', '.join(busy)}). Ustidan yozish uchun --force qo'shing.")

    todo = [t for t in tables if t in pg_tables]
    cur.execute("TRUNCATE " + ", ".join(todo) + " RESTART IDENTITY CASCADE")
    total = 0
    for t in todo:
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s", (t,))
        pg_cols = {r[0] for r in cur.fetchall()}
        lite_cols = [r[1] for r in lite.execute(f"PRAGMA table_info({t})")]
        cols = [c for c in lite_cols if c in pg_cols]
        data = [tuple(r[c] for c in cols) for r in lite.execute(f"SELECT {', '.join(cols)} FROM {t}")]
        if data:
            execute_values(cur, f"INSERT INTO {t} ({', '.join(cols)}) VALUES %s", data, page_size=500)
        if "id" in cols:
            cur.execute(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) "
                        f"FROM {t}")
        print(f"  {t}: {len(data)} ta")
        total += len(data)
    pg.commit()
    skipped = [t for t in tables if t not in pg_tables]
    if skipped:
        print("  (ko'chirilmadi, PostgreSQL'da yo'q: " + ", ".join(skipped) + ")")
    print(f"✅ Tayyor: {total} ta yozuv ko'chirildi. Endi botni Railway'da ishga tushiring.")


if __name__ == "__main__":
    main()
