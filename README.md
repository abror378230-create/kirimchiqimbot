# Nazorat Bot (Filiallar · Nazoratchi · Rahbar) — Railway Ready

Kitoblarni markaziy ombordan filiallarga tarqatish, filial sotuvlari, filial qarzlari va rahbar hisobotlari uchun Telegram bot.
Barcha tugmalar tavsifi — TTZ hujjatida.

## Railway'ga joylash (PostgreSQL bilan)
1. **railway.com** → New Project → **Deploy from GitHub repo** (shu papkani GitHub'ga yuklang) yoki kompyuterdan
   `railway up`. `.env` va `bot.db` GitHub'ga yuklanmaydi (`.gitignore`).
2. Shu loyihada **+ New → Database → PostgreSQL** qo'shing.
3. Bot servisi → **Variables** → quyidagilarni yozing (qiymatlarni `.env` faylingizdan oling, `py setup.py` ham ko'rsatadi):
```env
BOT_TOKEN=telegram_bot_token
DATABASE_URL=${{Postgres.DATABASE_URL}}
CONTROLLER_LOGIN=nazoratchi
CONTROLLER_PASSWORD=kuchli_parol_1
RAHBAR_LOGIN=rahbar
RAHBAR_PASSWORD=kuchli_parol_2
ADMIN_LOGIN=admin
ADMIN_PASSWORD=kuchli_parol_3
SECRET_KEY=.env_dagi_bilan_bir_xil
OWNER_ID=sizning_telegram_id
TZ_NAME=Asia/Tashkent
```
   `DATABASE_URL=${{Postgres.DATABASE_URL}}` — aynan shunday yoziladi, Railway o'zi PostgreSQL manzilini qo'yadi.
   Railway'da `DATABASE_URL` bo'lmasa bot **ishga tushmaydi** (SQLite u yerda har deployda o'chib ketadi).
   `SECRET_KEY` ni albatta qo'ying (`py setup.py` yaratadi) — filial parollari shu kalit bilan shifrlanadi.
4. Deploy. Logda `Baza: PostgreSQL` chiqsa — tayyor. Jadvallar o'zi yaratiladi.
5. **Bir vaqtda faqat bitta bot** ishlasin: kompyuterdagi botni to'xtating (bir token bilan ikkita bot ishlamaydi),
   Railway'da replikalar soni 1 (`railway.json` da shunday).

### Kompyuterdagi ma'lumotlarni Railway'ga ko'chirish (bir marta)
1. Kompyuterdagi botni to'xtating.
2. Railway → Postgres → **Connect** → **Public Network** dagi manzilni (`DATABASE_PUBLIC_URL`) nusxalang.
3. Bot papkasida: `py migrate_to_postgres.py "postgresql://postgres:...@...proxy.rlwy.net:12345/railway"`
   Hamma jadvallar (kitoblar, filiallar, loginlar, berishlar, sotuvlar, to'lovlar, zakaslar...) ko'chadi.
   PostgreSQL'da ma'lumot bo'lsa skript to'xtaydi; `--force` bilan ustidan yozadi.
4. `SECRET_KEY` Railway'da ham `.env` dagi bilan bir xil bo'lsin — aks holda filial parollarini ko'rib bo'lmaydi
   (loginlar baribir ishlaydi, «🔄 Yangi parol berish» bilan tiklanadi).

### Qo'shimcha sozlamalar (ixtiyoriy)
- `DAILY_REPORT_HOUR` (standart 21), `BACKUP_HOUR` (23), `SESSION_IDLE_HOURS` (12), `ADMIN_IDLE_MINUTES` (60),
  `REPORT_CHAT_IDS`, `DB_POOL_MAX` (PostgreSQL ulanishlar soni, standart 5).
- Eski `SELLER_LOGIN` / `SELLER_PASSWORD` endi ishlatilmaydi.

## Qanday ishlaydi (v8)
1. Nazoratchi **📚 Kitoblar → ➕ Kitob yaratish**: kitob nomi → daraja nomi → olish narxi → sotish narxi → omborga nechta kitob (0 = keyinroq).
2. Shundan keyin tugma chiqadi: **🚚 Shu kitobni filialga sotish**, **➕ Yana daraja qo'shish** yoki **✅ Tayyor**.
3. **🚚 Kitob sotish** (asosiy menyu): filial → kitob/daraja → soni. Kitob filial omboriga tushadi, summa filial **qarziga** yoziladi (8 ta × 50 000 = 400 000).
4. Filial **🛍 Kitob sotish** orqali o'quvchiga sotganda faqat kitob qoldig'i kamayadi. **Qarz kamaymaydi.**
5. Qarz faqat nazoratchining **💳 Qarzni to'lash** bo'limi orqali kamayadi:
   qarzi bor filiallar ro'yxati → filialni tanlash → qarz ko'rinadi → summa kiritiladi (yoki «To'liq to'lash»).
   Filialga xabar boradi: «200 000 so'm qarzingiz to'landi. Qolgan qarz: 200 000 so'm. Sana: ...».
   Summa qarzdan oshsa, 0 bo'lsa yoki raqam bo'lmasa — bot qabul qilmaydi. Xato kiritilsa: **❎ Oxirgi amalni bekor qilish**.
6. Kitob qaytarib olinsa (**↩️ Filialdan qaytarish**) qarz qaytarilgan kitoblar summasiga kamayadi.
7. Qarz = olingan kitoblar summasi − qaytarilganlar − to'lovlar. Har bir to'lov sanasi va qolgan qarz bilan
   Excel hisobotlarning **«Qarz to'lovlari»** varag'ida, rahbarning bugungi natijasida va filial tafsilotlarida ko'rinadi.

> v4 dan yangilanganda: eski «💵 Pul qabul qilish» yozuvlari avtomatik qarz to'lovi sifatida qayta hisoblanadi.


## v15: To'liq tekshiruv va zakas kunlari

- Zakas faqat **dushanba va seshanba** (`ORDER_DAYS=0,1`). Railway Variables'da `ORDER_DAYS` bo'lsa, uni o'chiring yoki `0,1` qiling.
- Rahbar: nazoratchini o'chirishda «❌ Yo'q» tugmasi ishlamas edi, tuzatildi.
- `tests/test_crawl.py`: har bir rolning hamma tugmalarini avtomatik bosib chiqadi va ombor/qarz hisobini tekshiradi.

## v14: Nazoratchi ham filial va login yaratadi

- Nazoratchi → «🔑 Filial parollari» → «➕ Yangi filial va login yaratish»: nom → login → parol («0» — avtomatik).
- Filial tanlanganda «✏️ Login/parolni o'zim yozaman» bilan mavjud filial loginini o'zgartirish mumkin.
- Parol xabari chatdan o'chiriladi, amal `secret_log` ga yoziladi, rahbarga xabar boradi.

## v13: Admin filial yaratadi
- **/admin → 🏢 Filiallar va loginlar**: «➕ Yangi filial yaratish» → nom → login → parol (yoki «0» — avtomatik parol).
  Mavjud filialni tanlab ham login/parol qo'yish mumkin. Parol yozilgan xabar va javob chatdan o'chiriladi,
  rahbarga xabar boradi, kim qachon qilgani yoziladi.

## v10: Kitoblar ro'yxati (katalog)
- Bot birinchi ishga tushganda (yoki yangilanganda bir marta) fan va darajalar ro'yxati bazaga yoziladi:
  ENGLISH (BEGINNER … PRE-IELTS LISTENING-READING), RUS TILI (A1 … C1), KOREYS TILI, HAMSHIRALIK, IT-DASTURLASH,
  ROUND UP (STATER), ESSENTIAL, ARAB TILI. Ro'yxat `main.py` dagi `BOOK_CATALOG` da.
- Filial zakasni shu ro'yxat bo'yicha beradi — kitob omborda bo'lishi shart emas.
- Chiqim/Kirim hisobotlari ham shu tartibda. Narxlarni nazoratchi «💰 Narx qo'yish» orqali qo'yadi.

## v10: Amalni bekor qilish, SMS o'chirildi, zakas har kuni
- **Nazoratchi → ❎ Amalni bekor qilish**: filial tanlanadi → shu filialning oxirgi amallari chiqadi
  (🚚 filialga sotilgan kitob, 🛍 o'quvchiga sotilgan kitob, 💳 qarz to'lovi) → ✅ tasdiqlash.
  🚚 bekor qilinsa — kitob filialdan chiqib nazoratchi (markaziy) omboriga qaytadi, qarz kamayadi.
  Filialda shu partiyadan sotilgan kitob bo'lsa, avval o'sha sotuv bekor qilinadi.
  🛍 bekor qilinsa — kitob filial omboriga qaytadi, sotuv summasi ayriladi. 💳 bekor qilinsa — qarz qaytadi.
  Filialga va rahbarga xabar boradi. Tarix o'chmaydi (jurnalda «Nazoratchi bekor qildi» deb yoziladi).
- **SMS yuborilmaydi**, «SMS jurnali» Excel'dan olib tashlandi. Hamma xabarlar faqat Telegram bot orqali.
- **Zakas faqat dushanba va seshanba** qilinadi (v14, `ORDER_DAYS` standart: `0,1`). Boshqa kunlarda bot zakasni qabul qilmaydi. Yetkazish sanasi faqat **shanba**:
  navbatdagi 4 ta shanba sanasidan biri tanlanadi.

## v10: Chiqim / Kirim hisobotlari (shablon bo'yicha)
- **📊 Hisobotlar → 🧾 Chiqim: sotilgan kitoblar** — «CHIQIM: SOTILGAN KITOBLAR HISOBOTI» shabloni: T/R, FAN, DARAJASI,
  OMBORDA BOR (davr davomida bo'lgan), NARXI, SOTILDI SONI, JAMI SONI (oy boshidan), SUMMASI, OMBORDA QOLDI, JAMI qatori
  va imzo joylari. Birinchi varaq — hamma filiallar, keyin har bir filial alohida varaqda.
- **📥 Kirim: sotib olingan kitoblar** — «KIRIM: KITOB SOTIB OLINDI» shabloni: FAN, DARAJA, 1 DONA SUMMASI (olish narxi),
  SONI, JAMI SUMMASI, IZOH, imzo joylari. Markaziy omborga qo'shilgan kitoblardan (bekor qilinganlari ayriladi).
- Davr: bugun, kecha, shu oy, o'tgan oy. Har kuni `DAILY_REPORT_HOUR` da (standart 21:00) chiqim hisoboti va
  (kirim bo'lsa) kirim hisoboti **rahbar va nazoratchilarga** avtomatik yuboriladi.

## v10: parollar, xavfsizlik, xatolarni tuzatish
- **Nazoratchi → 🔑 Filial parollari**: filialni tanlasa login va parol ko'rinadi (parol yashirin, bosib ochiladi).
  Bu xabar **60 soniyadan keyin chatdan o'chadi**. Kim qachon ko'rgani yoziladi (`secret_log`).
  **🔄 Yangi parol berish** — yangi parol yaratiladi, eski parol ishlamaydi, filial xodimlari tizimdan chiqariladi,
  rahbarga xabar boradi. Rahbar ham «🔑 Filial loginlari» ichida parolni ko'ra oladi.
- v10 dan oldin berilgan parollar faqat xesh ko'rinishida saqlangan, ularni ko'rib bo'lmaydi. Har bir filialga bir marta
  «🔄 Yangi parol berish» bosing (yoki rahbar qayta kiritsin), shundan keyin parol ko'rinadi.
- Parollar bazada **shifrlangan** (`SECRET_KEY` bilan), zaxira faylidan ham o'qib bo'lmaydi.
- **Rahbar paneli faqat login/parol bilan** (`RAHBAR_LOGIN`, `RAHBAR_PASSWORD`). Avval `OWNER_ID` egasi parolsiz kirardi,
  endi u ham parol kiritadi.
- Uzoq harakat bo'lmasa avtomatik chiqarish: nazoratchi va rahbar 12 soat (`SESSION_IDLE_HOURS`), admin 60 daqiqa
  (`ADMIN_IDLE_MINUTES`). Filial chiqarilmaydi.
- **Nazoratchi → ✏️ Xatoni to'g'rilash** (filialda bu tugma yo'q): filial → oxirgi 30 kundagi sotuv → nima noto'g'ri:
  📚 Kitob / 🔢 Soni / 💰 Summa → to'g'ri qiymat → ✅ Tuzatish. Sotuv **hamma joyda avtomatik** tuzatiladi: filial ombori,
  sotuvlar tarixi, kunlik/oylik hisobot (o'sha sotuv sanasida), Excel. Tarix o'chmaydi: eski yozuv «tuzatildi» deb qoladi.
  Filialga va **rahbarga «✏️ To'g'rilandi»** xabari boradi. Qarz o'zgarmaydi (sotuv qarzga ta'sir qilmaydi).
- Excel'da yangi **«Tuzatishlar»** varag'i, rahbarning bugungi natijasida tuzatishlar soni.

## v9: Kitob zakasi
- Filialda **🛒 Kitob zakas qilish** — faqat **dushanba va seshanba** (`ORDER_DAYS=0,1`, boshqa kunlarda bot rad etadi).
  Qadamlar: fan → kitob nomi (daraja) → nechta → ✅ tasdiqlash va yuborish. Yetkazish sanasi avtomatik —
  **o'sha haftaning shanbasi** (dushanba yoki seshanba zakasi → shu hafta shanba).
- Zakas tushganda nazoratchi(lar), admin va rahbarga xabar boradi. **🛒 Zakaslar** bo'limi nazoratchida va /admin panelida:
  yangi zakaslar ro'yxati va har bir shanba uchun kitoblar bo'yicha jami son.
- Nazoratchi zakasni ochib **🚚 Berish** bosadi → odatdagi kitob berish (son, tasdiqlash). Kitob filialga tushadi, qarz oshadi,
  zakas «bajarildi» bo'ladi (kamroq berilsa izohda yoziladi). Yoki **❌ Rad etish** (sabab bilan) — filialga xabar boradi.
- Zakasning o'zi qarzga yozilmaydi — qarz faqat kitob haqiqatda berilganda oshadi.
- Filialda **📋 Zakaslarim**: holati (yangi / bajarildi / rad etildi) va yangi zakasni qaytarib olish.
- Hisobotlar: Excel'da **«Zakaslar»** varag'i, rahbarning bugungi natijasida zakaslar soni va kutilayotganlar.

## v8 da o'zgarganlar
- Bot endi **faqat kitoblar** uchun: «Suv berish», «Xo'jalik», «Konstovar» olib tashlandi, Excel'ga ham tushmaydi
  (eski ma'lumotlar bazada qoladi, lekin ko'rsatilmaydi).
- Filialdagi «Oxirgi sotuvni bekor qilish» va nazoratchidagi «Oxirgi amalni bekor qilish», rahbardagi «To'lovni tuzatish»
  olib tashlandi — hamma orqaga qaytarish endi **/admin** panelida.
- **🛡 /admin paneli** (alohida login/parol: `ADMIN_LOGIN`, `ADMIN_PASSWORD`). Botga `/admin` yoziladi. U yerda:
  - 🛍 **Sotuvni bekor qilish** — o'quvchi kitobni qaytarsa (qisman ham: 5 tadan 2 tasi). Kitob filial omboriga qaytadi.
  - 🚚 **Berishni bekor qilish** — filialga xato/ortiqcha berilgan kitob omborga qaytadi, qarz kamayadi (qisman ham).
  - ↩️ **Qaytarishni bekor qilish** — kitob yana filialga o'tadi, qarz qaytadi.
  - 💳 **To'lovni bekor qilish yoki summasini tuzatish**.
  - 📥 **Ombor kirimini bekor qilish** — omborga xato son kiritilgan bo'lsa.
  - 📜 **Bekor qilishlar tarixi** va 📊 **Amallar jurnali (Excel)**.
  Har bir amal uchun sabab yozish va tasdiqlash majburiy. Hech narsa o'chirilmaydi — teskari yozuv qo'shiladi.
  Filialga va rahbarga xabar boradi. Muddat cheklovi yo'q (istalgan kungi amal).

## v7 da qo'shilganlar (TTZ bo'yicha, batafsil: AUDIT.md)
- Kitob yaratishda narx so'ralmaydi — narx alohida «💰 Narx qo'yish» bo'limida, **narx tarixi** saqlanadi («🧾 Narx tarixi»).
- Kitob va daraja o'chirilmaydi, **arxivlanadi** («♻️ Arxivdan qaytarish» bor).
- **Tarix o'chmaydi:** sotuv, berish, qaytarish, to'lovni bekor qilish va to'lovni tuzatish teskari/tuzatish yozuvi bilan.
- Kitob berish va qarz to'lashda **tasdiqlash** qadami.
- **SMS** (Eskiz.uz): to'lovdan keyin filial telefoniga, holati «SMS jurnali»da. SMS xatosi to'lovni bekor qilmaydi.
- Kunlik hisobot Excel bilan, `REPORT_CHAT_IDS` dagi Telegram guruhlariga ham; yuborish jurnali.
- Filial: «🧾 Sotuvlar tarixi» (davr bo'yicha, Excel), kitoblar sahifasida kirim/sotilgan/qoldiq.
- Rahbar: «📈 Umumiy natija»da oxirgi 7 kun. Excel: «Amallar jurnali», «Filiallar ombori».
- Avtomatik testlar: `python -m pytest -q tests`.

SMS sozlamalari: `SMS_PROVIDER=eskiz`, `ESKIZ_EMAIL`, `ESKIZ_PASSWORD`, `SMS_FROM` (4546), ixtiyoriy `SMS_TEMPLATE`.

## v6 da qo'shilganlar
- **Narx partiyalar bo'yicha.** Har bir berish o'z narxi bilan alohida partiya. Sotuv va qaytarish eng eski partiyadan,
  o'sha partiya narxida hisoblanadi, shuning uchun narx o'zgarsa ham qarz to'g'ri qoladi.
- **🏢 Filiallarni boshqarish** (Rahbar): yangi filial qo'shish, nomini o'zgartirish (tarix va qarz yangi nomga o'tadi),
  yopish (qarzi va kitobi bo'lmasa) va qayta ochish.
- **👮 Nazoratchilar** (Rahbar): har bir nazoratchiga alohida login/parol. Hisobotlarda «Ism [login]» ko'rinadi.
  Parol o'zgarsa yoki nazoratchi o'chirilsa, u botdan avtomatik chiqariladi. `.env` dagi asosiy nazoratchi ham ishlayveradi.
- **✏️ To'lovni tuzatish** (Rahbar): istalgan kungi to'lov summasini o'zgartirish yoki o'chirish, sababi majburiy.
  Filial va nazoratchilarga xabar boradi, Excel'da «To'lov tuzatishlari» varag'i bor.
- **Har bir qarz to'lovida rahbarga xabar** boradi (kim kiritgani bilan).
- **📑 Akt sverka** (Nazoratchi, Rahbar va Filialning o'zi): shu oy / o'tgan oy / hamma vaqt uchun Excel —
  davr boshidagi qarz, har bir harakat va qoldiq, davr oxiridagi qarz, imzo joylari.
- **🔔 Haftalik qarz eslatmasi**: qarzdor filiallarga (standart: dushanba 10:00), rahbar va nazoratchilarga ro'yxat.
- **💾 Kunlik zaxira nusxa**: har kuni (standart 23:00) rahbarga bazaning to'liq nusxasi (.json.gz) va umumiy Excel.
  Rahbar menyusidagi «💾 Zaxira nusxa» tugmasi bilan istalgan payt olish mumkin.
- Avtomatik ishlar bajarilganini bazada eslab qoladi: bot qayta ishga tushsa ikki marta yubormaydi,
  belgilangan soatda o'chiq bo'lsa — yonishi bilan (o'sha kuni) yuboradi.
- Yangilangandan keyin hamma bir marta qaytadan login qiladi (xavfsizlik uchun yangi sessiya tizimi).

Sozlamalar (ixtiyoriy): `BACKUP_HOUR` (23), `REMINDER_WEEKDAY` (0 = dushanba), `REMINDER_HOUR` (10; -1 = o'chiq).

## Birinchi ishga tushirish
1. Rahbar botga kiradi → «🔑 Filial loginlari» → har bir filialga login va parol beradi.
2. Nazoratchi kitob, daraja va narxlarni yaratadi, omborga kitob qo'shadi, filiallarga beradi.
3. Filial xodimlari «🏢 Filiallar» orqali o'z login/paroli bilan kiradi.

## Oson sozlash (oyna orqali)
```bash
python setup.py
```
Oyna ochiladi: **Bot token** va **Telegram ID** kiritiladi, `.env` yoziladi va (xohlasangiz) bot darhol ishga tushadi.
Telegram ID egasi Rahbar bo'limiga parolsiz kiradi (`OWNER_ID`). Oyna ochilmasa, savollar terminalda so'raladi.

## Local
```bash
pip install -r requirements.txt
python main.py
```
