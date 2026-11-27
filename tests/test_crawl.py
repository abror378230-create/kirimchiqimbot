"""Har bir rolning hamma menyu tugmalari va inline tugmalarini avtomatik bosib chiqish (v14 audit).

Xato (exception), javobsiz qolgan tugma, "eskirgan"/"tushunmadim" javoblari qayd etiladi.
"""
import asyncio
import traceback

from aiogram.methods import EditMessageReplyMarkup, EditMessageText, SendDocument, SendMessage
from aiogram.types import InlineKeyboardMarkup

from test_acceptance import A, B, C, F, FU, add_stock, admin_login, env, give, pay, set_price, settle, setup  # noqa

BAD = ("eskirgan", "Tushunmadim", "bo'limingiz uchun emas", "Avval tizimga kiring", "Traceback")
# Qaytarib bo'lmaydigan / sessiyani buzadigan tugmalar: crawl paytida bosilmaydi
SKIP_PREFIX = ("lgy:", "exit", "logout")


def callbacks(out):
    res = []
    for x in out:
        mk = getattr(x, "reply_markup", None)
        if isinstance(mk, InlineKeyboardMarkup):
            for row in mk.inline_keyboard:
                for b in row:
                    if b.callback_data:
                        res.append(b.callback_data)
    return res


def reply_buttons(out):
    res = []
    for x in out:
        mk = getattr(x, "reply_markup", None)
        if mk is not None and hasattr(mk, "keyboard"):
            for row in mk.keyboard:
                for b in row:
                    res.append(b.text)
    return res


def test_crawl_all_buttons(env):
    h, M = env, env.M
    problems = []
    stats = {"pressed": 0, "said": 0}

    async def safe_say(uid, text, ctx):
        stats["said"] += 1
        try:
            r = await h.say(uid, text)
        except Exception:
            problems.append(f"EXC say {ctx} '{text}': {traceback.format_exc(limit=3)}")
            return "", [], []
        out = list(h.out)
        if not out:
            problems.append(f"JAVOBSIZ say {ctx} '{text}'")
        for b in BAD:
            if b in r:
                problems.append(f"YOMON JAVOB say {ctx} '{text}': {r[:150]!r}")
        return r, callbacks(out), reply_buttons(out)

    async def safe_press(uid, data, ctx):
        stats["pressed"] += 1
        stats.setdefault("kinds", set()).add(data.split(":")[0])
        try:
            r = await h.press(uid, data)
        except Exception:
            problems.append(f"EXC press {ctx} '{data}': {traceback.format_exc(limit=3)}")
            return "", []
        out = list(h.out)
        if not out:
            problems.append(f"JAVOBSIZ press {ctx} '{data}'")
        for b in BAD:
            if b in r:
                problems.append(f"YOMON JAVOB press {ctx} '{data}': {r[:150]!r}")
        return r, callbacks(out)

    async def crawl(uid, menu_text, ctx, depth=3, limit=25):
        _, cbs, _ = await safe_say(uid, menu_text, ctx)
        seen = set()
        frontier = [(cb, [menu_text]) for cb in cbs]
        n = 0
        while frontier and n < limit:
            cb, path = frontier.pop(0)
            if cb in seen or cb.startswith(SKIP_PREFIX):
                continue
            seen.add(cb)
            n += 1
            # holatni qayta tiklash: yo'lni boshidan bosib chiqamiz
            await h.say(uid, menu_text)
            for p in path[1:]:
                await h.press(uid, p)
            _, nxt = await safe_press(uid, cb, f"{ctx}>{'>'.join(path[1:])}")
            if len(path) < depth:
                frontier += [(x, path + [cb]) for x in nxt if x not in seen]

    async def go():
        lid = await setup(h)
        await add_stock(h, lid, 100)
        await set_price(h, lid, 30000, 50000)
        await give(h, lid, 20)
        await h.say(FU, M.BTN_F_SELL); await h.press(FU, f"fsell:{lid}"); await h.say(FU, "3")
        await pay(h, 100000)
        await admin_login(h)

        # Filial
        for t in M.FILIAL_MENU:
            if t != M.BTN_EXIT:
                await crawl(FU, t, "Filial")
        # Nazoratchi
        for t in M.CTRL_MENU:
            if t in (M.BTN_EXIT,):
                continue
            await crawl(C, t, "Nazoratchi")
        await h.say(C, M.BTN_C_BOOKS)
        for t in M.BOOK_MENU:
            if t != M.BTN_BACK:
                await h.say(C, M.BTN_C_BOOKS)
                await crawl(C, t, "Nazoratchi/Kitoblar")
        for t in M.REPORT_MENU:
            if t != M.BTN_BACK:
                await h.say(C, M.BTN_REPORTS)
                await crawl(C, t, "Nazoratchi/Hisobot")
        # Nazoratchi: filial tanlanadigan menyular
        for t in (M.BTN_C_GIVE, M.BTN_C_RETURN):
            await h.say(C, t)
            await crawl(C, F, f"Nazoratchi/{t}")
        # Rahbar
        for t in M.BOSS_MENU:
            if t != M.BTN_EXIT:
                await crawl(B, t, "Rahbar")
        for t in M.REPORT_MENU:
            if t != M.BTN_BACK:
                await h.say(B, M.BTN_REPORTS)
                await crawl(B, t, "Rahbar/Hisobot")
        # Admin
        for t in M.ADMIN_MENU:
            if t != M.BTN_EXIT:
                await crawl(A, t, "Admin")
        for t in (M.BTN_A_SALE, M.BTN_A_GIVE, M.BTN_A_RET, M.BTN_A_PAY):
            await h.say(A, t)
            await crawl(A, F, f"Admin/{t}")
        # Detektor o'zi ishlayaptimi: eskirgan tugma albatta qayd etilishi kerak
        n0 = len(problems)
        await safe_press(C, "zzz_yoq_tugma", "selftest")
        assert len(problems) == n0 + 1, "detektor ishlamadi"
        problems.pop()
        # Rejali vazifalar
        for key, *_rest in M.JOBS:
            fn = _rest[-1]
            try:
                await fn(h.bot)
            except Exception:
                problems.append(f"EXC job {key}: {traceback.format_exc(limit=3)}")
        await settle()
        # Chiqish
        for uid in (FU, C, B, A):
            r = await h.say(uid, M.BTN_EXIT)
            if not h.out:
                problems.append(f"JAVOBSIZ chiqish {uid}")

    asyncio.run(go())
    problems.extend(invariants(M))
    print(f"\nBosildi: {stats['pressed']} inline, {stats['said']} menyu/matn")
    print("Tugma turlari:", " ".join(sorted(stats.get("kinds", ()))))
    print("\n".join(problems) or "Muammo yo'q")
    assert not problems, "\n".join(problems)


def invariants(M):
    """Ombor va qarz hisob-kitobi bir-biriga mosligini tekshiradi."""
    bad = []
    with M.tx() as t:
        for lv in t.all("SELECT id FROM levels"):
            lid = lv["id"]
            ins = int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM stock_ins WHERE level_id=?", (lid,)) or 0)
            cen = M.central_qty(t, lid)
            fil = int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_stock WHERE level_id=?", (lid,)) or 0)
            sold = int(t.val("SELECT COALESCE(SUM(qty),0) AS v FROM filial_sales WHERE level_id=?", (lid,)) or 0)
            if ins != cen + fil + sold:
                bad.append(f"OMBOR MOS EMAS level {lid}: kirim {ins} != markaz {cen} + filial {fil} + sotilgan {sold}")
            if cen < 0 or fil < 0:
                bad.append(f"MANFIY QOLDIQ level {lid}: markaz {cen}, filial {fil}")
        for r in t.all("SELECT filial, level_id, qty FROM filial_stock"):
            lots = int(t.val("SELECT COALESCE(SUM(qty_left),0) AS v FROM filial_lots WHERE filial=? AND level_id=?",
                             (r["filial"], r["level_id"])) or 0)
            if lots != int(r["qty"] or 0):
                bad.append(f"PARTIYA MOS EMAS {r['filial']} level {r['level_id']}: ombor {r['qty']} != partiyalar {lots}")
        for f in M.FILIALS:
            d = M.filial_debt(t, f)
            last = t.one("SELECT debt_after FROM filial_payments WHERE filial=? ORDER BY id DESC LIMIT 1", (f,))
            if d < -0.01:
                bad.append(f"MANFIY QARZ {f}: {d}")
    return bad


def test_order_days_monday_tuesday_only(env):
    """v14: zakas faqat dushanba va seshanba; boshqa kunlarda menyu ham, tasdiqlash ham rad etiladi."""
    h, M = env, env.M
    import datetime as dt
    assert M.ORDER_DAYS == {0, 1}

    async def go():
        await setup(h)
        bid = M.val("SELECT id AS v FROM books"); lid = M.val("SELECT id AS v FROM levels")
        real = M.now_dt
        base = dt.datetime(2026, 11, 23, 10, 0)  # dushanba
        for wd in range(7):
            M.now_dt = lambda d=base + dt.timedelta(days=wd): d
            r = await h.say(FU, M.BTN_F_ORDER)
            if wd in (0, 1):
                assert "Qaysi fan" in r, (wd, r)
            else:
                assert "faqat Dushanba, Seshanba" in r, (wd, r)
        # dushanba boshlangan zakas chorshanba tasdiqlansa — rad etiladi
        M.now_dt = lambda: base
        await h.say(FU, M.BTN_F_ORDER); await h.press(FU, f"ob:{bid}"); await h.press(FU, f"ol:{lid}")
        await h.say(FU, "2"); await h.press(FU, "oq")
        days = M.order_dates()
        assert days[0] == dt.date(2026, 11, 28) and all(d.weekday() == 5 for d in days)
        await h.press(FU, f"od:{days[0]}")
        M.now_dt = lambda: base + dt.timedelta(days=2)
        r = await h.press(FU, "ook")
        assert "tugadi" in r and M.val("SELECT COUNT(*) AS v FROM orders") == 0
        M.now_dt = real

    asyncio.run(go())


def test_audit_rare_flows(env):
    """Kam ishlatiladigan tugmalar: kitob ustasi, berishni bekor qilish, arxiv, filial yopish/ochish/nomini
    o'zgartirish, nazoratchi qo'shish/o'chirish, zakasni filial bekor qilishi."""
    h, M = env, env.M

    async def go():
        lid = await setup(h)
        bid = M.val("SELECT id AS v FROM books")
        await add_stock(h, lid, 50)
        # kitob ustasi: narx -> yana daraja -> filialga sotish
        r = await h.press(C, f"wizprice:{lid}")
        assert "olish narxi" in r
        await h.say(C, "20000"); r = await h.say(C, "40000")
        assert M.val("SELECT sell_price AS v FROM levels WHERE id=?", (lid,)) == 40000
        await h.press(C, f"wizlevel:{bid}")
        r = await h.say(C, "Elementary")
        assert "Elementary" in r and M.val("SELECT COUNT(*) AS v FROM levels") == 2
        r = await h.press(C, f"wizgive:{lid}")
        assert "Qaysi filialga" in r
        await h.say(C, F)
        r = await h.say(C, "5")
        assert "Tasdiqlaysizmi" in r, r
        # berishni tasdiqlashdan oldin bekor qilish
        r = await h.press(C, "givex")
        assert "Bekor qilindi" in r and h.debt(F) == 0
        await h.say(C, M.BTN_C_GIVE); await h.say(C, F); await h.press(C, f"give:{lid}"); await h.say(C, "5")
        await h.press(C, "giveok")
        assert h.debt(F) == 200000
        # arxiv: daraja -> qaytarish
        lid2 = M.val("SELECT id AS v FROM levels WHERE name='Elementary'")
        await h.say(C, M.BTN_C_BOOKS); await h.say(C, M.BTN_LEVEL_DELETE)
        await h.press(C, f"book:{bid}"); await h.press(C, f"level:{lid2}")
        r = await h.press(C, f"dellevel:{lid2}")
        assert "arxivga olindi" in r
        r = await h.say(C, M.BTN_ARCHIVE)
        assert "Elementary" in str(h.out)
        assert "qaytarildi" in await h.press(C, f"unarch:l:{lid2}")
        # zakas: filial o'zi bekor qiladi (sinov uchun bugun ham zakas kuni)
        M.ORDER_DAYS.update(range(7))
        await h.say(FU, M.BTN_F_ORDER)
        await h.press(FU, f"ob:{bid}"); await h.press(FU, f"ol:{lid}"); await h.say(FU, "3"); await h.press(FU, "oq")
        days = M.order_dates()
        await h.press(FU, f"od:{days[0]}"); await h.press(FU, "ook")
        oid = M.val("SELECT MAX(id) AS v FROM orders")
        assert oid, "zakas yaratilmadi"
        r = await h.say(FU, M.BTN_F_ORDERS)
        assert f"ofc:{oid}" in str(h.out)
        r = await h.press(FU, f"ofc:{oid}")
        assert "bekor qilindi" in r and M.val("SELECT status AS v FROM orders WHERE id=?", (oid,)) == "cancelled"
        # rahbar: qarzli filialni yopib bo'lmaydi
        fid = M.FILIAL_IDS[F]
        await h.say(B, M.BTN_B_FMANAGE)
        r = await h.press(B, f"fmoff:{fid}")
        assert "yopib bo'lmaydi" in r
        # bo'sh filialni yopish va qayta ochish
        other = [f for f in M.FILIALS if f != F][0]
        oid2 = M.FILIAL_IDS[other]
        assert "yopildi" in await h.press(B, f"fmoff:{oid2}")
        assert other not in M.FILIALS
        assert "qayta ochildi" in await h.press(B, f"fmon:{oid2}")
        assert other in M.FILIALS
        # filial nomini o'zgartirish: qarz, ombor va login yangi nomga o'tadi
        await h.say(B, M.BTN_B_FMANAGE); await h.press(B, f"fmr:{fid}")
        await h.say(B, "8-Olmazor-yangi")
        assert "8-Olmazor-yangi" in M.FILIALS and F not in M.FILIALS
        assert h.debt("8-Olmazor-yangi") == 200000
        assert M.val("SELECT qty AS v FROM filial_stock WHERE filial='8-Olmazor-yangi'") == 5
        r = await h.say(FU, M.BTN_F_DEBT)
        assert "200.000" in r, r
        # rahbar: nazoratchi qo'shish, "yo'q" bosish, o'chirish
        await h.say(B, M.BTN_B_CTRLS); await h.press(B, "ca:add")
        await h.say(B, "Alisher"); await h.say(B, "alisher"); await h.say(B, "apass99")
        cid = M.val("SELECT id AS v FROM controller_accounts WHERE login='alisher'")
        assert cid
        await h.press(B, f"ca:{cid}"); await h.press(B, f"cad:{cid}")
        r = await h.press(B, "pfx")
        assert "eskirgan" not in r and M.val("SELECT COUNT(*) AS v FROM controller_accounts") == 1
        await h.press(B, f"cadok:{cid}")
        assert M.val("SELECT COUNT(*) AS v FROM controller_accounts") == 0
        # kitobni arxivlash
        await h.say(C, M.BTN_C_BOOKS); await h.say(C, M.BTN_BOOK_DELETE)
        r = await h.press(C, f"book:{bid}")
        assert "qaytarib oling" in r  # filialda kitobi bor kitobni arxivlab bo'lmaydi

    asyncio.run(go())
    assert not invariants(M), invariants(M)
