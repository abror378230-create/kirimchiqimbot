"""TTZ (12-bo'lim) qabul qilish sinovlari. Telegram'ga ulanmaydi: bot so'rovlari ushlab olinadi.

Ishga tushirish:  pip install -r requirements.txt pytest && python -m pytest -q tests
"""
import asyncio
import datetime
import gzip
import io
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
    monkeypatch.setenv("CONTROLLER_LOGIN", "c")
    monkeypatch.setenv("CONTROLLER_PASSWORD", "cpass1")
    monkeypatch.setenv("RAHBAR_LOGIN", "b")
    monkeypatch.setenv("RAHBAR_PASSWORD", "bpass1")
    monkeypatch.setenv("ADMIN_LOGIN", "adm")
    monkeypatch.setenv("ADMIN_PASSWORD", "apass1")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "test.db"))
    # PostgreSQL'da sinash: TEST_DATABASE_URL=postgresql://user:pass@host:port/postgres  (har test uchun alohida baza)
    pg_admin = os.environ.get("TEST_DATABASE_URL", "")
    pg_db = None
    if pg_admin:
        import uuid
        import psycopg2
        pg_db = "nbtest_" + uuid.uuid4().hex[:10]
        con = psycopg2.connect(pg_admin)
        con.autocommit = True
        con.cursor().execute(f"CREATE DATABASE {pg_db}")
        con.close()
        monkeypatch.setenv("DATABASE_URL", pg_admin.rsplit("/", 1)[0] + "/" + pg_db)
    else:
        monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("OWNER_ID", "")
    monkeypatch.setenv("SMS_PROVIDER", "eskiz")
    monkeypatch.setenv("REPORT_CHAT_IDS", "-1001")
    monkeypatch.setenv("SEED_CATALOG", os.environ.get("TEST_SEED_CATALOG", "0"))
    monkeypatch.chdir(tmp_path)  # load_dotenv haqiqiy .env ni o'qimasin
    sys.path.insert(0, str(ROOT))
    sys.modules.pop("main", None)
    import main as M
    from aiogram import Bot, Dispatcher
    from aiogram.fsm.storage.memory import MemoryStorage
    from aiogram.methods import SendDocument, SendMessage
    from aiogram.types import CallbackQuery, Chat, Message, Update, User

    out, sms = [], []

    async def fake_call(self, method, request_timeout=None):
        out.append(method)
        if isinstance(method, (SendMessage, SendDocument)):
            return Message(message_id=1, date=datetime.datetime.now(), chat=Chat(id=method.chat_id, type="private"), text="x")
        return True

    async def fake_sms(phone, text):
        sms.append((phone, text))
        if "FAIL" in os.environ.get("SMS_TEST_MODE", ""):
            raise RuntimeError("provider down")
        return "ok"

    monkeypatch.setattr(Bot, "__call__", fake_call)
    monkeypatch.setattr(M, "sms_provider_send", fake_sms)
    orig_sleep = asyncio.sleep
    monkeypatch.setattr(M.asyncio, "sleep", lambda *_: orig_sleep(0))
    bot = Bot(os.environ["BOT_TOKEN"])
    dp = Dispatcher(storage=MemoryStorage())
    M.setup_dispatcher(dp)
    M.init_db()
    counter = [0]

    class H:
        pass

    h = H()
    h.M, h.out, h.sms, h.bot = M, out, sms, bot

    def texts():
        return [getattr(x, "text", None) or getattr(x, "caption", None) or "" for x in out]

    async def say(uid, text):
        counter[0] += 1
        out.clear()
        u = User(id=uid, is_bot=False, first_name=f"u{uid}")
        await dp.feed_update(bot, Update(update_id=counter[0], message=Message(
            message_id=counter[0], date=datetime.datetime.now(), chat=Chat(id=uid, type="private"), from_user=u, text=text)))
        return "\n---\n".join(texts())

    async def press(uid, data):
        counter[0] += 1
        if os.environ.get("PRESS_LOG"):
            with open(os.environ["PRESS_LOG"], "a") as fh:
                fh.write(data + "\n")
        out.clear()
        u = User(id=uid, is_bot=False, first_name=f"u{uid}")
        msg = Message(message_id=5, date=datetime.datetime.now(), chat=Chat(id=uid, type="private"), from_user=u, text="x")
        await dp.feed_update(bot, Update(update_id=counter[0], callback_query=CallbackQuery(
            id=str(counter[0]), from_user=u, chat_instance="c", message=msg, data=data)))
        return "\n---\n".join(texts())

    h.say, h.press = say, press

    def debt(f):
        with M.tx() as t:
            return M.filial_debt(t, f)

    h.debt = debt
    h.run = lambda coro: asyncio.get_event_loop().run_until_complete(coro) if False else asyncio.run(coro)
    yield h
    sys.path.remove(str(ROOT))
    if pg_db:
        con = psycopg2.connect(pg_admin)
        con.autocommit = True
        con.cursor().execute(f"DROP DATABASE IF EXISTS {pg_db} WITH (FORCE)")
        con.close()


C, FU, B, FU2, A = 1, 2, 3, 5, 9


async def settle():
    """Fondagi vazifalar (SMS) tugashini kutish."""
    for _ in range(50):
        await asyncio.sleep(0)
F = "8-Olmazor"


async def setup(h):
    M = h.M
    await h.say(B, M.BTN_BOSS); await h.say(B, "b"); await h.say(B, "bpass1")
    await h.say(B, M.BTN_B_LOGINS); await h.say(B, F); await h.say(B, "olm"); await h.say(B, "fpass1")
    await h.say(FU, M.BTN_FILIALS); await h.say(FU, "olm"); await h.say(FU, "fpass1")
    await h.say(C, M.BTN_CTRL); await h.say(C, "c"); await h.say(C, "cpass1")
    # 1-2: kitob yaratish faqat nom + daraja, narx so'ralmaydi
    await h.say(C, M.BTN_C_BOOKS); await h.say(C, M.BTN_BOOK_CREATE); await h.say(C, "English")
    r = await h.say(C, "Beginner")
    assert "Narx kitob yaratishda emas" in r and "olish narxi" not in r
    lid = M.val("SELECT id AS v FROM levels")
    return lid


async def admin_login(h):
    M = h.M
    await h.say(A, "/admin"); await h.say(A, "adm")
    r = await h.say(A, "apass1")
    assert "Admin" in r


async def set_price(h, lid, buy, sell):
    M = h.M
    await h.say(C, M.BTN_C_BOOKS); await h.say(C, M.BTN_PRICE)
    await h.press(C, f"book:{M.val('SELECT id AS v FROM books')}"); await h.press(C, f"level:{lid}")
    await h.say(C, str(buy))
    return await h.say(C, str(sell))


async def add_stock(h, lid, qty):
    M = h.M
    await h.say(C, M.BTN_C_BOOKS); await h.say(C, M.BTN_STOCK_ADD)
    await h.press(C, f"book:{M.val('SELECT id AS v FROM books')}"); await h.press(C, f"level:{lid}")
    return await h.say(C, str(qty))


async def give(h, lid, qty, f=F):
    M = h.M
    await h.say(C, M.BTN_C_GIVE); await h.say(C, f); await h.press(C, f"give:{lid}")
    r = await h.say(C, str(qty))
    assert "Tasdiqlaysizmi" in r
    return await h.press(C, "giveok")


async def pay(h, amount, f=F):
    M = h.M
    await h.say(C, M.BTN_C_PAY); await h.press(C, f"pd:{M.FILIAL_IDS[f]}")
    r = await h.say(C, str(amount))
    if "Tasdiqlaysizmi" not in r:
        return r
    return await h.press(C, "pdok")


def test_full_flow(env):
    h, M = env, env.M

    async def go():
        lid = await setup(h)
        await add_stock(h, lid, 100)
        # 5: narxsiz kitobni berib bo'lmaydi
        await h.say(C, M.BTN_C_GIVE); await h.say(C, F)
        r = await h.press(C, f"give:{lid}")
        assert "narxi qo'yilmagan" in r
        # 3: narx qo'yish va tarix
        await set_price(h, lid, 30000, 50000)
        assert M.val("SELECT COUNT(*) AS v FROM price_history") == 1
        # 6: berish -> filial ombori va qarz ko'payadi
        r = await give(h, lid, 50)
        assert "2.500.000" in r and h.debt(F) == 2_500_000
        assert M.val("SELECT qty AS v FROM filial_stock WHERE filial=?", (F,)) == 50
        # 13: narx o'zgarsa eski qarz o'zgarmaydi
        await set_price(h, lid, 35000, 60000)
        assert h.debt(F) == 2_500_000
        await give(h, lid, 10)
        assert h.debt(F) == 3_100_000
        # 7: sotuv omborni kamaytiradi, qarzni emas
        await h.say(FU, M.BTN_F_SELL); await h.press(FU, f"fsell:{lid}")
        r = await h.say(FU, "4")
        assert "Sotildi" in r and h.debt(F) == 3_100_000
        assert M.val("SELECT qty AS v FROM filial_stock WHERE filial=?", (F,)) == 56
        # mavjuddan ko'p sotib bo'lmaydi
        await h.say(FU, M.BTN_F_SELL); await h.press(FU, f"fsell:{lid}")
        assert "yetarli emas" in await h.say(FU, "1000")
        await h.say(FU, M.BTN_BACK)
        # qaytarish eng eski partiya narxida: 10 ta x 50 000
        await h.say(C, M.BTN_C_RETURN); await h.say(C, F); await h.press(C, f"ret:{lid}")
        await h.say(C, "10")
        assert h.debt(F) == 2_600_000
        # 8: qisman to'lov; validatsiya
        assert "Faqat raqam" in await pay(h, "abc")
        await h.say(C, M.BTN_BACK)
        assert "qarzdan katta" in await pay(h, 99_000_000)
        await h.say(C, M.BTN_BACK)
        r = await pay(h, 100000)
        assert "100.000 so'm qarz to'landi" in r and h.debt(F) == 2_500_000
        # 9: SMS yuborilmaydi, faqat Telegram xabar
        await pay(h, 100000); await pay(h, 50000)
        await settle()
        assert h.sms == [] and h.debt(F) == 2_350_000
        # Admin: to'lovni bekor qilish tarixni o'chirmaydi (teskari yozuv)
        await admin_login(h)
        n_before = M.val("SELECT COUNT(*) AS v FROM filial_payments")
        pid = M.val("SELECT MAX(id) AS v FROM filial_payments")
        await h.say(A, M.BTN_A_PAY); await h.say(A, F); await h.press(A, f"ap:pay:{pid}"); await h.press(A, "apm:del")
        await h.say(A, "xato kiritilgan")
        await h.press(A, "aok")
        assert M.val("SELECT COUNT(*) AS v FROM filial_payments") == n_before + 1
        assert h.debt(F) == 2_400_000
        # Admin: to'lov summasini tuzatish (asl yozuv o'zgarmaydi)
        first = M.val("SELECT MIN(id) AS v FROM filial_payments")
        await h.say(A, M.BTN_A_PAY); await h.say(A, F); await h.press(A, f"ap:pay:{first}"); await h.press(A, "apm:edit")
        await h.say(A, "10000"); await h.say(A, "noto'g'ri yozilgan")
        r = await h.press(A, "aok")
        assert "tuzatildi" in r and h.debt(F) == 2_490_000
        assert M.val("SELECT amount AS v FROM filial_payments WHERE id=?", (first,)) == 100000
        # 10: filial faqat o'z filiali akt sverkasini oladi
        other = M.FILIAL_IDS[M.FILIALS[0]]
        assert "eskirgan" in await h.press(FU, f"akt:{other}:a")
        await h.press(FU, f"akt:{M.FILIAL_IDS[F]}:a")
        doc = [x for x in h.out if type(x).__name__ == "SendDocument"][0]
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(doc.document.data))["Akt sverka"]
        closing = [r for r in ws.iter_rows(values_only=True) if r[0] == "Davr oxiridagi qarz"][0][1]
        assert closing == h.debt(F)
        # filial nazoratchi tugmasini ishlata olmaydi
        assert "bo'limingiz uchun emas" in await h.say(FU, M.BTN_C_PAY)
        # 11, 14: Excel va amallar jurnali
        name, data = M.build_report("", "t")
        wb = load_workbook(io.BytesIO(data))
        for sheet in ("Filiallar", "Berilgan kitoblar", "Filial sotuvlari", "Qarz to'lovlari", "Filiallar ombori",
                      "Amallar jurnali", "Narx tarixi"):
            assert sheet in wb.sheetnames
        jr = list(wb["Amallar jurnali"].iter_rows(values_only=True))
        assert any(r[2] == "To'lovni bekor qilish" for r in jr) and any(r[2] == "To'lov tuzatish" for r in jr)
        # 12: Telegram hisobot guruhga yuboriladi va jurnalga yoziladi
        h.out.clear()
        await M.job_daily_report(h.bot)
        assert M.val("SELECT COUNT(*) AS v FROM report_log WHERE chat_id=-1001") == 1
        # zaxira nusxa
        h.out.clear()
        await M.job_backup(h.bot)
        d = [x for x in h.out if type(x).__name__ == "SendDocument"][0].document.data
        assert "filial_payments" in json.loads(gzip.decompress(d))["tables"]

    asyncio.run(go())


def test_archive_and_menu_buttons(env):
    h, M = env, env.M

    async def go():
        lid = await setup(h)
        # nom kiritish paytida menyu tugmasi kitob nomi bo'lib qolmaydi
        await h.say(C, M.BTN_C_BOOKS); await h.say(C, M.BTN_BOOK_CREATE)
        await h.say(C, M.BTN_C_STOCK)
        assert M.val("SELECT COUNT(*) AS v FROM books") == 1
        # arxivlash tarixni o'chirmaydi va qaytarish mumkin
        bid = M.val("SELECT id AS v FROM books")
        await h.say(C, M.BTN_C_BOOKS); await h.say(C, M.BTN_BOOK_DELETE); await h.press(C, f"book:{bid}")
        await h.press(C, f"delbook:{bid}")
        assert M.val("SELECT COUNT(*) AS v FROM books") == 1 and M.book_buttons() is None
        await h.say(C, M.BTN_ARCHIVE)
        await h.press(C, f"unarch:b:{bid}")
        assert M.book_buttons() is not None
        assert lid

    asyncio.run(go())


def test_filial_and_controller_management(env):
    h, M = env, env.M

    async def go():
        await setup(h)
        await h.say(B, M.BTN_B_FMANAGE); await h.press(B, "fm:add")
        assert "qo'shildi" in await h.say(B, "14-Yunusobod")
        assert "14-Yunusobod" in M.FILIALS
        fid = M.FILIAL_IDS["14-Yunusobod"]
        await h.press(B, f"fmr:{fid}")
        await h.say(B, "14-Yunusobod yangi")
        assert "14-Yunusobod yangi" in M.FILIALS and "14-Yunusobod" not in M.FILIALS
        # alohida nazoratchi, parol almashsa chiqariladi
        await h.say(B, M.BTN_B_CTRLS); await h.press(B, "ca:add")
        await h.say(B, "Ali"); await h.say(B, "ali"); await h.say(B, "apass12")
        await h.say(4, M.BTN_CTRL); await h.say(4, "ali")
        assert "Xush kelibsiz" in await h.say(4, "apass12")
        aid = M.val("SELECT id AS v FROM controller_accounts")
        await h.press(B, f"cap:{aid}"); await h.say(B, "newpass9")
        assert "Avval tizimga kiring" in await h.say(4, M.BTN_C_STOCK)

    asyncio.run(go())


def test_admin_reversals(env):
    h, M = env, env.M

    async def go():
        lid = await setup(h)
        await add_stock(h, lid, 100)
        await set_price(h, lid, 30000, 50000)
        await give(h, lid, 20)
        assert h.debt(F) == 1_000_000
        # filial 5 ta sotdi, o'quvchi 2 tasini qaytardi -> admin sotuvdan 2 tasini bekor qiladi
        await h.say(FU, M.BTN_F_SELL); await h.press(FU, f"fsell:{lid}"); await h.say(FU, "5")
        assert M.BTN_F_SELL in M.FILIAL_MENU and not any("bekor" in b for b in M.FILIAL_MENU)
        # admin bo'lmagan foydalanuvchi /admin bilan parolsiz kira olmaydi
        await h.say(FU2, "/admin"); await h.say(FU2, "adm")
        assert "xato" in await h.say(FU2, "wrong")
        await admin_login(h)
        sid = M.val("SELECT MAX(id) AS v FROM filial_sales")
        await h.say(A, M.BTN_A_SALE); await h.say(A, F)
        r = await h.press(A, f"ap:sale:{sid}")
        assert "5 ta" in r
        assert "1 dan 5 gacha" in await h.say(A, "9")
        await h.say(A, "2"); await h.say(A, "o'quvchi kitobni qaytardi")
        r = await h.press(A, "aok")
        assert "Sotuv bekor qilindi" in r
        assert M.val("SELECT qty AS v FROM filial_stock WHERE filial=?", (F,)) == 17
        assert M.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_sales") == 3
        assert h.debt(F) == 1_000_000  # sotuv qarzga ta'sir qilmaydi
        assert M.val("SELECT COUNT(*) AS v FROM filial_sales") == 2  # asl sotuv o'chmagan
        # yana 3 tasini bekor qilish mumkin, 4 tasini emas
        await h.say(A, M.BTN_A_SALE); await h.say(A, F)
        assert "3 ta" in await h.press(A, f"ap:sale:{sid}")
        await h.say(A, M.BTN_BACK)
        # berishni qisman bekor qilish: 17 ta qolgan (3 tasi sotilgan) -> eng ko'pi 17
        gid = M.val("SELECT id AS v FROM book_gives WHERE kind='give'")
        await h.say(A, M.BTN_A_GIVE); await h.say(A, F)
        assert "17 ta" in await h.press(A, f"ap:give:{gid}")
        await h.say(A, "7"); await h.say(A, "ortiqcha berilgan"); await h.press(A, "aok")
        assert h.debt(F) == 650_000
        with M.tx() as t:
            assert M.central_qty(t, lid) == 87
        # ombor kirimini bekor qilish
        stid = M.val("SELECT id AS v FROM stock_ins")
        await h.say(A, M.BTN_A_STOCK); await h.press(A, f"ap:stock:{stid}")
        await h.say(A, "10"); await h.say(A, "noto'g'ri son"); await h.press(A, "aok")
        with M.tx() as t:
            assert M.central_qty(t, lid) == 77
        # qaytarish va uni bekor qilish
        await h.say(C, M.BTN_C_RETURN); await h.say(C, F); await h.press(C, f"ret:{lid}"); await h.say(C, "4")
        assert h.debt(F) == 450_000
        rid = M.val("SELECT MAX(id) AS v FROM book_gives WHERE kind='return'")
        await h.say(A, M.BTN_A_RET); await h.say(A, F); await h.press(A, f"ap:ret:{rid}")
        await h.say(A, "adashib kiritilgan"); await h.press(A, "aok")
        assert h.debt(F) == 650_000
        log = await h.say(A, M.BTN_A_LOG)
        assert "o'quvchi kitobni qaytardi" in log and "noto'g'ri son" in log
        # Excel: suv/xo'jalik varaqlari yo'q, jurnalda sabab bor
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(M.build_report("", "t")[1]))
        assert "Suv" not in wb.sheetnames and "Xo'jalik va konstovar" not in wb.sheetnames
        notes = [r[10] for r in wb["Amallar jurnali"].iter_rows(values_only=True)]
        assert any("o'quvchi kitobni qaytardi" in str(n) for n in notes)

    asyncio.run(go())


def test_orders(env):
    """v9: filial zakasi — faqat ruxsat etilgan kunlarda, shanba sanasi, nazoratchi bajaradi yoki rad etadi."""
    h, M = env, env.M

    async def go():
        lid = await setup(h)
        await add_stock(h, lid, 100)
        await set_price(h, lid, 30000, 50000)
        bid = M.val("SELECT id AS v FROM books")
        # ruxsat etilmagan kun
        M.ORDER_DAYS.clear(); M.ORDER_DAYS.add((M.now_dt().weekday() + 1) % 7)
        assert "faqat" in await h.say(FU, M.BTN_F_ORDER)
        M.ORDER_DAYS.update(range(7))
        # zakas: fan -> kitob -> son -> tasdiq -> shanba -> tasdiq
        assert "Qaysi fan" in await h.say(FU, M.BTN_F_ORDER)
        await h.press(FU, f"ob:{bid}")
        await h.press(FU, f"ol:{lid}")
        r = await h.say(FU, "20")
        assert "Tasdiqlaysizmi" in r
        dates = M.order_dates()
        assert len(dates) == 4 and all(x.weekday() == 5 for x in dates) and 0 < (dates[0] - M.now_dt().date()).days <= 7
        assert "shanba" in await h.press(FU, "oq")
        day = dates[1]
        assert day.strftime("%d.%m.%Y") in await h.press(FU, f"od:{day.isoformat()}")
        await h.say(FU, M.BTN_F_ORDER); await h.press(FU, f"ob:{bid}"); await h.press(FU, f"ol:{lid}")
        await h.say(FU, "20"); await h.press(FU, "oq"); await h.press(FU, f"od:{day.isoformat()}")
        r = await h.press(FU, "ook")
        o = M.one("SELECT * FROM orders")
        assert o["status"] == "new" and o["qty"] == 20 and o["deliver_date"] == day.isoformat()
        assert h.debt(F) == 0  # zakasning o'zi qarz emas
        # nazoratchi ko'radi va bajaradi (qisman)
        assert "Beginner" in await h.say(C, M.BTN_C_ORDERS)
        await h.press(C, f"oc:{o['id']}")
        await h.press(C, f"ogv:{o['id']}")
        assert "Tasdiqlaysizmi" in await h.say(C, "15")
        r = await h.press(C, "giveok")
        assert "bajarildi" in r and h.debt(F) == 750_000
        o = M.one("SELECT * FROM orders")
        assert o["status"] == "done" and o["given_qty"] == 15
        # ikkinchi zakas -> admin rad etadi
        await h.say(FU, M.BTN_F_ORDER); await h.press(FU, f"ob:{bid}"); await h.press(FU, f"ol:{lid}")
        await h.say(FU, "5"); await h.press(FU, "oq"); await h.press(FU, f"od:{dates[0].isoformat()}")
        await h.press(FU, "ook")
        oid = M.val("SELECT MAX(id) AS v FROM orders")
        await admin_login(h)
        await h.say(A, M.BTN_A_ORDERS); await h.press(A, f"oc:{oid}"); await h.press(A, f"orj:{oid}")
        await h.say(A, "omborda yo'q")
        assert M.val("SELECT status AS v FROM orders WHERE id=?", (oid,)) == "rejected"
        r = await h.say(FU, M.BTN_F_ORDERS)
        assert "omborda yo'q" in r
        # Excel'da "Zakaslar" varag'i
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(M.build_report("", "t")[1]))
        assert "Zakaslar" in wb.sheetnames and wb["Zakaslar"].max_row >= 3

    asyncio.run(go())


def test_v10_security_and_logins(env):
    """v10: nazoratchi filial parolini ko'radi (xabar o'chadi), yangi parol beradi; rahbar ham parol bilan kiradi."""
    h, M = env, env.M
    import time as _time
    from aiogram.methods import DeleteMessage

    async def go():
        await setup(h)
        # shifrlash: to'g'ri ochiladi, buzilgan matn ochilmaydi
        tok = M.seal("fpass1")
        assert M.unseal(tok) == "fpass1" and "fpass1" not in tok
        assert M.unseal(tok[:-4] + ("AAAA" if not tok.endswith("AAAA") else "BBBB")) is None
        assert "fpass1" not in str(M.one("SELECT * FROM filial_accounts")["pwd_enc"])
        fid = M.FILIAL_IDS[F]
        assert "Filialni tanlang" in await h.say(C, M.BTN_C_LOGINS)
        r = await h.press(C, f"lg:{fid}")
        await settle()
        assert "olm" in r and "fpass1" in r
        assert any(isinstance(x, DeleteMessage) for x in h.out), "parol xabari o'chirilishi kerak"
        assert M.val("SELECT COUNT(*) AS v FROM secret_log WHERE action LIKE 'parolni%'") == 1
        # yangi parol: eski parol ishlamaydi, filial chiqariladi, rahbarga xabar
        await h.press(C, f"lgn:{fid}")
        r = await h.press(C, f"lgy:{fid}")
        await settle()
        assert "Yangi parol saqlandi" in r and "olm" in r
        assert M.get_session(FU) is None
        await h.say(FU, M.BTN_FILIALS); await h.say(FU, "olm")
        assert "xato" in await h.say(FU, "fpass1")
        newpwd = M.unseal(M.one("SELECT pwd_enc FROM filial_accounts")["pwd_enc"])
        await h.say(FU, M.BTN_FILIALS); await h.say(FU, "olm")
        assert "Xush kelibsiz" in await h.say(FU, newpwd)
        # bot egasi ham Rahbar bo'limiga parolsiz kira olmaydi
        M.OWNER_ID = 777
        assert "Login" in await h.say(777, M.BTN_BOSS)
        await h.say(777, "x"); await h.say(777, "y")
        assert M.get_session(777) is None
        # uzoq harakatsizlik: rahbar tizimdan chiqariladi, filial chiqmaydi
        M.SESSION_SEEN[B] = _time.time() - 13 * 3600
        assert "tizimdan chiqarildingiz" in await h.say(B, M.BTN_B_TODAY)
        assert M.get_session(B) is None
        M.SESSION_SEEN[FU] = _time.time() - 100 * 3600
        assert "chiqarildingiz" not in await h.say(FU, M.BTN_F_DEBT)

    asyncio.run(go())


def test_v10_sale_fix(env):
    """v10: nazoratchi filial sotuvidagi xatoni tuzatadi — ombor, hisobot hamma joyda yangilanadi, rahbarga xabar."""
    h, M = env, env.M

    async def go():
        lid = await setup(h)
        bid = M.val("SELECT id AS v FROM books")
        M.execute("INSERT INTO levels(book_id, name) VALUES(?,?)", (bid, "Elementary"))
        lid2 = M.val("SELECT MAX(id) AS v FROM levels")
        await add_stock(h, lid, 50); await add_stock(h, lid2, 50)
        await set_price(h, lid, 30000, 50000); await set_price(h, lid2, 40000, 70000)
        await give(h, lid, 10); await give(h, lid2, 10)
        debt = h.debt(F)
        await h.say(B, M.BTN_B_TODAY)  # rahbar kirgan
        assert M.BTN_C_FIX in M.CTRL_MENU and all("Xato" not in b for b in M.FILIAL_MENU)
        await h.say(FU, M.BTN_F_SELL); await h.press(FU, f"fsell:{lid}"); await h.say(FU, "5")
        sid = M.val("SELECT MAX(id) AS v FROM filial_sales")
        sale_dt = M.val("SELECT dt AS v FROM filial_sales WHERE id=?", (sid,))
        fid = M.FILIAL_IDS[F]

        def fstock(l):
            return M.val("SELECT qty AS v FROM filial_stock WHERE filial=? AND level_id=?", (F, l))

        def sold(l):
            return M.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_sales WHERE filial=? AND level_id=?", (F, l))

        def active():
            return M.val("SELECT MAX(id) AS v FROM filial_sales WHERE ref_id IS NULL AND COALESCE(cancelled,0)=0")

        async def fix(field, value, book=False):
            assert "Qaysi filial" in await h.say(C, M.BTN_C_FIX)
            assert "Qaysi sotuv" in await h.press(C, f"cff:{fid}")
            await h.press(C, f"cfs:{active()}")
            await h.press(C, f"cfk:{field}")
            r = await (h.press(C, f"cfb:{value}") if book else h.say(C, value))
            assert "Tuzatilsinmi" in r, r
            return await h.press(C, "cfok")

        # 1) soni: 5 emas 3
        r = await fix("qty", "3")
        assert "Tuzatildi" in r and "To'g'rilandi" in r and "xatoni tuzatdi" in r  # rahbar va filialga xabar
        assert fstock(lid) == 7 and sold(lid) == 3 and h.debt(F) == debt
        new = M.one("SELECT * FROM filial_sales WHERE id=?", (active(),))
        assert new["dt"] == sale_dt and int(new["qty"]) == 3 and float(new["total"]) == 150000
        # mavjuddan ko'p son yozib bo'lmaydi
        await h.say(C, M.BTN_C_FIX); await h.press(C, f"cff:{fid}"); await h.press(C, f"cfs:{active()}")
        await h.press(C, "cfk:qty")
        assert "yetarli" in await h.say(C, "500")
        # 2) summa
        await fix("sum", "120 000")
        assert M.val("SELECT COALESCE(SUM(total),0) AS v FROM filial_sales WHERE filial=?", (F,)) == 120000
        # 3) kitob: Beginner emas Elementary
        await fix("book", lid2, book=True)
        assert fstock(lid) == 10 and fstock(lid2) == 7 and sold(lid) == 0 and sold(lid2) == 3
        assert h.debt(F) == debt
        assert M.val("SELECT COUNT(*) AS v FROM sale_fixes WHERE status='done'") == 3
        # hisobot: Tuzatishlar varag'i, jurnal belgisi, rahbar natijasi
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(M.build_report("", "t")[1]))
        assert wb["Tuzatishlar"].max_row >= 4
        kinds = [r[2] for r in wb["Amallar jurnali"].iter_rows(values_only=True)]
        assert "Sotuv tuzatildi (eski yozuv)" in kinds
        assert "Bugun tuzatilgan sotuvlar: 3" in M.boss_today_text()

    asyncio.run(go())


def test_v10_forms(env):
    """v10: rahbar bergan shablonlar — CHIQIM (sotilgan kitoblar) va KIRIM (sotib olingan kitoblar)."""
    h, M = env, env.M
    from aiogram.methods import SendDocument
    from openpyxl import load_workbook

    async def go():
        lid = await setup(h)
        await add_stock(h, lid, 40)
        await set_price(h, lid, 30000, 50000)
        await give(h, lid, 10)
        await h.say(FU, M.BTN_F_SELL); await h.press(FU, f"fsell:{lid}"); await h.say(FU, "4")
        tp = M.today_prefix()
        wb = load_workbook(io.BytesIO(M.build_chiqim_report(tp)[1]))
        assert wb.sheetnames[0].startswith("Jami") and F in wb.sheetnames
        ws = wb[F]
        assert "CHIQIM" in ws["A1"].value and ws["D4"].value == "OMBORDA BOR"
        row = [c.value for c in ws[5]]
        assert row[1] == "ENGLISH" and row[2] == "BEGINNER"
        assert row[3:9] == [10, 50000, 4, 4, 200000, 6]  # bor, narx, sotildi, oy boshidan, summa, qoldi
        tot = [c.value for c in ws[6]]
        assert tot[2] == "JAMI:" and tot[7] == 200000
        name, data, total = M.build_kirim_report(tp)
        ws = load_workbook(io.BytesIO(data))["Kirim"]
        assert "KIRIM" in ws["A1"].value and total == 40
        assert [c.value for c in ws[5]][3:6] == [30000, 40, 1200000]
        # o'tgan oy: hech narsa yo'q, qoldiq to'g'ri qaytadan hisoblanadi
        prev = M.akt_prefix("p")
        row = [c.value for c in load_workbook(io.BytesIO(M.build_chiqim_report(prev)[1]))[F][5]]
        assert row[3] is None and row[8] is None
        # menyu orqali va kunlik avtomatik yuborish (rahbar va nazoratchiga)
        await h.say(C, M.BTN_REPORTS)
        assert "qaysi davr" in await h.say(C, M.BTN_XLS_CHIQIM)
        await h.press(C, "rf:chiqim:d")
        assert any(isinstance(x, SendDocument) for x in h.out)
        await h.say(B, M.BTN_B_TODAY)
        h.out.clear()
        await M.job_daily_forms(h.bot)
        chats = {x.chat_id for x in h.out if isinstance(x, SendDocument)}
        assert {B, C} <= chats

    asyncio.run(go())


def test_v10_ctrl_undo(env):
    """v10: nazoratchi «Amalni bekor qilish»: filial -> amal -> tasdiqlash. Kitob va summalar joyiga qaytadi."""
    h, M = env, env.M

    async def go():
        lid = await setup(h)
        await add_stock(h, lid, 50)
        await set_price(h, lid, 30000, 50000)
        await give(h, lid, 10)
        await h.say(B, M.BTN_B_TODAY)
        await h.say(FU, M.BTN_F_SELL); await h.press(FU, f"fsell:{lid}"); await h.say(FU, "4")
        fid = M.FILIAL_IDS[F]
        assert "Qaysi filialdan" in await h.say(C, M.BTN_C_UNDO)
        r = await h.press(C, f"cu:{fid}")
        assert "Qaysi amal" in r
        sid = M.val("SELECT MAX(id) AS v FROM filial_sales")
        assert "filial omboriga qaytadi" in await h.press(C, f"cuo:sale:{sid}")
        r = await h.press(C, "cuy")
        assert "Bekor qilindi" in r and "Nazoratchi amalni bekor qildi" in r and "Amal bekor qilindi" in r
        assert M.val("SELECT qty AS v FROM filial_stock WHERE filial=?", (F,)) == 10
        assert M.val("SELECT COALESCE(SUM(total),0) AS v FROM filial_sales") == 0
        # ikkinchi marta bosilsa — eskirgan
        assert "eskirgan" in await h.press(C, "cuy")
        # filialga sotilgan kitobni bekor qilish: kitob omborga, qarz kamayadi
        gid = M.val("SELECT MAX(id) AS v FROM book_gives WHERE kind='give'")
        await h.say(C, M.BTN_C_UNDO); await h.press(C, f"cu:{fid}")
        assert "nazoratchi omboriga qaytadi" in await h.press(C, f"cuo:give:{gid}")
        assert "markaziy omborga qaytdi" in await h.press(C, "cuy")
        assert h.debt(F) == 0
        with M.tx() as t:
            assert M.central_qty(t, lid) == 50 and M.filial_qty(t, F, lid) == 0
        # filialda sotilgan kitob bo'lsa, berishni bekor qilib bo'lmaydi (avval sotuv bekor qilinadi)
        await give(h, lid, 5)
        await h.say(FU, M.BTN_F_SELL); await h.press(FU, f"fsell:{lid}"); await h.say(FU, "2")
        gid = M.val("SELECT MAX(id) AS v FROM book_gives WHERE kind='give'")
        await h.say(C, M.BTN_C_UNDO); await h.press(C, f"cu:{fid}"); await h.press(C, f"cuo:give:{gid}")
        assert "sotilgan" in await h.press(C, "cuy")
        assert h.debt(F) == 250000
        sid = M.val("SELECT MAX(id) AS v FROM filial_sales")
        await h.say(C, M.BTN_C_UNDO); await h.press(C, f"cu:{fid}"); await h.press(C, f"cuo:sale:{sid}"); await h.press(C, "cuy")
        await h.say(C, M.BTN_C_UNDO); await h.press(C, f"cu:{fid}"); await h.press(C, f"cuo:give:{gid}"); await h.press(C, "cuy")
        assert h.debt(F) == 0
        # to'lovni bekor qilish
        await give(h, lid, 2); await pay(h, 40000)
        pid = M.val("SELECT MAX(id) AS v FROM filial_payments")
        await h.say(C, M.BTN_C_UNDO); await h.press(C, f"cu:{fid}"); await h.press(C, f"cuo:pay:{pid}")
        await h.press(C, "cuy")
        assert h.debt(F) == 100000
        with M.tx() as t:
            assert M.filial_qty(t, F, lid) == 2

    asyncio.run(go())


def test_v10_catalog_orders(tmp_path, monkeypatch, request):
    """v10: zakas kitoblar ro'yxati (katalog) bo'yicha — omborda bo'lmasa ham zakas qilinadi."""
    monkeypatch.setenv("TEST_SEED_CATALOG", "1")
    h = request.getfixturevalue("env")
    M = h.M

    async def go():
        books = [r["name"] for r in M.rows("SELECT name FROM books ORDER BY id")]
        assert books == [b for b, _ in M.BOOK_CATALOG]
        assert M.val("SELECT COUNT(*) AS v FROM levels") == sum(len(lv) for _, lv in M.BOOK_CATALOG) == 19
        M.init_db()  # qayta ishga tushganda takrorlanmaydi
        assert M.val("SELECT COUNT(*) AS v FROM levels") == 19
        assert M.val("SELECT COALESCE(SUM(qty),0) AS v FROM book_stock") == 0
        await h.say(B, M.BTN_BOSS); await h.say(B, "b"); await h.say(B, "bpass1")
        await h.say(B, M.BTN_B_LOGINS); await h.say(B, F); await h.say(B, "olm"); await h.say(B, "fpass1")
        await h.say(FU, M.BTN_FILIALS); await h.say(FU, "olm"); await h.say(FU, "fpass1")
        M.ORDER_DAYS.update(range(7))  # sinov kuni zakas kuni bo'lmasligi mumkin
        assert "Qaysi fan" in await h.say(FU, M.BTN_F_ORDER)
        rus = M.val("SELECT id AS v FROM books WHERE name='RUS TILI'")
        await h.press(FU, f"ob:{rus}")
        b1 = M.val("SELECT id AS v FROM levels WHERE name='RUS TILI B1'")
        assert "RUS TILI B1" in await h.press(FU, f"ol:{b1}")
        await h.say(FU, "7"); await h.press(FU, "oq")
        await h.press(FU, f"od:{M.order_dates()[0].isoformat()}")
        assert "Zakas yuborildi" in await h.press(FU, "ook")
        o = M.one("SELECT * FROM orders")
        assert o["book_name"] == "RUS TILI" and o["level_name"] == "RUS TILI B1" and o["qty"] == 7
        # Chiqim hisoboti katalog tartibida
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(M.build_chiqim_report(M.today_prefix())[1]))[F]
        assert [ws.cell(row=r, column=3).value for r in (5, 13, 18)] == ["BEGINNER", "RUS TILI A1", "KOREYS TILI"]

    asyncio.run(go())


def test_migrate_sqlite_to_postgres(tmp_path, monkeypatch, request):
    """SQLite -> PostgreSQL ko'chirish skripti (faqat TEST_DATABASE_URL berilganda)."""
    pg_admin = os.environ.get("TEST_DATABASE_URL", "")
    if not pg_admin:
        pytest.skip("TEST_DATABASE_URL berilmagan")
    import subprocess
    import uuid
    import psycopg2
    monkeypatch.delenv("TEST_DATABASE_URL")
    h = request.getfixturevalue("env")
    M = h.M

    async def go():
        lid = await setup(h)
        await add_stock(h, lid, 30)
        await set_price(h, lid, 30000, 50000)
        await give(h, lid, 10)
        await pay(h, 100000)
        await h.say(FU, M.BTN_F_SELL); await h.press(FU, f"fsell:{lid}"); await h.say(FU, "3")
    asyncio.run(go())
    debt = h.debt(F)
    counts = {t: M.val(f"SELECT COUNT(*) AS v FROM {t}") for t in ("book_gives", "filial_sales", "filial_payments",
                                                                    "filial_accounts", "levels", "filials")}
    db = "nbmig_" + uuid.uuid4().hex[:8]
    con = psycopg2.connect(pg_admin)
    con.autocommit = True
    con.cursor().execute(f"CREATE DATABASE {db}")
    url = pg_admin.rsplit("/", 1)[0] + "/" + db
    try:
        r = subprocess.run([sys.executable, str(ROOT / "migrate_to_postgres.py"), url, "--sqlite", os.environ["SQLITE_PATH"]],
                           capture_output=True, text=True, cwd=str(tmp_path))
        assert r.returncode == 0, r.stdout + r.stderr
        pg = psycopg2.connect(url)
        cur = pg.cursor()
        for t, n in counts.items():
            cur.execute(f"SELECT COUNT(*) FROM {t}")
            assert cur.fetchone()[0] == n, t
        cur.execute("SELECT (SELECT COALESCE(SUM(total),0) FROM book_gives WHERE filial=%s) - "
                    "(SELECT COALESCE(SUM(amount),0) FROM filial_payments WHERE filial=%s)", (F, F))
        assert float(cur.fetchone()[0]) == debt
        cur.execute("INSERT INTO book_gives(filial, qty) VALUES('x', 1) RETURNING id")  # ketma-ketlik to'g'ri davom etadi
        assert cur.fetchone()[0] == counts["book_gives"] + 1
        pg.rollback()
        pg.close()
        r = subprocess.run([sys.executable, str(ROOT / "migrate_to_postgres.py"), url, "--sqlite", os.environ["SQLITE_PATH"]],
                           capture_output=True, text=True, cwd=str(tmp_path))
        assert r.returncode != 0 and "--force" in (r.stdout + r.stderr)  # ikkinchi marta ustidan yozmaydi
    finally:
        con.cursor().execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        con.close()


def test_v13_admin_creates_filial(env):
    """v13: admin o'zi filial yaratadi va login/parol qo'yadi; parol xabari o'chadi; filial shu login bilan kiradi."""
    h, M = env, env.M
    from aiogram.methods import DeleteMessage

    async def go():
        await admin_login(h)
        await h.say(B, M.BTN_BOSS); await h.say(B, "b"); await h.say(B, "bpass1")
        assert "Filiallar va loginlar" in await h.say(A, M.BTN_A_FILIALS)
        await h.press(A, "afn")
        assert "bor" in await h.say(A, F)  # mavjud nom qabul qilinmaydi
        assert "login yozing" in await h.say(A, "14-Yunusobod")
        await h.say(A, "yunus")
        r = await h.say(A, "ypass77")
        await settle()
        assert "Filial yaratildi" in r and "ypass77" in r and "filiali yaratildi" in r  # rahbarga xabar
        assert sum(isinstance(x, DeleteMessage) for x in h.out) >= 2  # parol yozilgan xabar va javob o'chadi
        assert "14-Yunusobod" in M.FILIALS
        assert "ypass77" not in str(M.one("SELECT * FROM filial_accounts WHERE login='yunus'")["pwd_enc"])
        await h.say(FU, M.BTN_FILIALS); await h.say(FU, "yunus")
        assert "Xush kelibsiz" in await h.say(FU, "ypass77")
        # mavjud filialga login/parol qo'yish (avtomatik parol)
        fid = M.FILIAL_IDS[F]
        await h.say(A, M.BTN_A_FILIALS); await h.press(A, f"afl:{fid}")
        assert "berilgan" in await h.say(A, "yunus")  # boshqa filial logini qabul qilinmaydi
        await h.say(A, "olmazor")
        r = await h.say(A, "0")
        assert "Login va parol saqlandi" in r
        pwd = M.unseal(M.one("SELECT pwd_enc FROM filial_accounts WHERE login='olmazor'")["pwd_enc"])
        assert pwd and len(pwd) == 8 and pwd in r
        # filial admini admin tugmasini ishlata olmaydi
        assert "Filiallar va loginlar" not in await h.say(FU, M.BTN_A_FILIALS)

    asyncio.run(go())


def test_v14_controller_creates_filial(env):
    """v14: nazoratchi ham filial yaratadi va o'zi login/parol qo'yadi; rahbarga xabar boradi."""
    h, M = env, env.M
    from aiogram.methods import DeleteMessage

    async def go():
        await setup(h)
        r = await h.say(C, M.BTN_C_LOGINS)
        assert "Yangi filial" in r
        await h.press(C, "afn")
        assert "bor" in await h.say(C, F)  # mavjud nom qabul qilinmaydi (IsFilial ushlab qolmaydi)
        assert "login yozing" in await h.say(C, "15-Chilonzor")
        assert "berilgan" in await h.say(C, "olm")  # boshqa filial logini band
        await h.say(C, "chilon")
        r = await h.say(C, "cpass77")
        await settle()
        assert "Filial yaratildi" in r and "cpass77" in r
        assert "Nazoratchi" in r and "filiali yaratildi" in r  # rahbarga xabar
        assert sum(isinstance(x, DeleteMessage) for x in h.out) >= 2
        assert "15-Chilonzor" in M.FILIALS
        assert M.val("SELECT COUNT(*) AS v FROM secret_log WHERE role='controller' AND filial='15-Chilonzor'") == 1
        await h.say(FU, M.BTN_EXIT)
        await h.say(FU, M.BTN_FILIALS); await h.say(FU, "chilon")
        assert "Xush kelibsiz" in await h.say(FU, "cpass77")
        # mavjud filial loginini nazoratchi o'zi yozadi
        fid = M.FILIAL_IDS[F]
        r = await h.press(C, f"lg:{fid}")
        assert f"afl:{fid}" in str(h.out[-1]) or "o'zim yozaman" in str(h.out)
        await h.press(C, f"afl:{fid}")
        await h.say(C, "olmazor2")
        r = await h.say(C, "newpass9")
        assert "Login va parol saqlandi" in r
        assert M.unseal(M.one("SELECT pwd_enc FROM filial_accounts WHERE login='olmazor2'")["pwd_enc"]) == "newpass9"
        # nazoratchi menyusi qaytadi (admin menyusi emas)
        assert M.BTN_C_GIVE in str(h.out[-1]) or M.BTN_C_GIVE in str(h.out[-2])

    asyncio.run(go())
