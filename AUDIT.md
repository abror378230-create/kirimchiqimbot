# TTZ bo'yicha audit (v7, v8 izohlari bilan)

TTZ: "Book & Branch Management System" (`docs/TTZ_uz.md`). Platforma — Telegram bot (veb-panel emas): 3 ta panel = 3 ta bo'lim.

| # | Talab | v6 dagi holat | v7 da nima qilindi |
|---|---|---|---|
| 2 | 3 panel, login/parol, rolga qarab cheklov | Bor (Nazoratchi, Filial, Rahbar). Har bir rol tugmasi server tomonida tekshiriladi | O'zgarmadi |
| 2 | Filial faqat o'z filialini ko'radi | Bor | Akt sverka va sotuvlar tarixida ham tekshiriladi (test bor) |
| 3.1 | Kitob yaratish: faqat nom + daraja, til yo'q | Nom + daraja, lekin darhol narx so'ralardi | Yaratishda narx so'ralmaydi; «💰 Narx qo'yish» tugmasi taklif qilinadi |
| 3.1–3.2 | Kitob/darajani tarixni buzmasdan arxivlash | O'chirilardi | «🗄 Arxivlash» + «♻️ Arxivdan qaytarish». Tarix saqlanadi |
| 3.1 | Qidiruv/filtr | Yo'q | Telegram tugmalari ro'yxat ko'rinishida; qidiruv qo'shilmadi (kitoblar soni kam) |
| 3.3 | Narx alohida bo'limda, o'zgartirish tarixi | Narx bo'limi bor, tarix yo'q | «🧾 Narx tarixi»: eski/yangi narx, sana, kim. Excel «Narx tarixi» varag'i |
| 3.3 | Narxsiz kitobni berib bo'lmaydi | Bor | O'zgarmadi (test bor) |
| 3.4 | Berish: narx avtomatik, tasdiqlash, snapshot | Narx avtomatik va snapshot bor, tasdiqlash yo'q | Berishdan oldin «✅ Tasdiqlash» qadami |
| 3.5, 11.2 | Qarz = berilgan qiymat − to'lovlar; sotuv qarzni kamaytirmaydi | Bor (v5) | O'zgarmadi (test bor) |
| 3.6 | To'lov: qarz ko'rinadi, summa, tasdiqlash, ortiqcha to'lov yo'q | Bor, tasdiqlash yo'q | «✅ Tasdiqlash» qadami qo'shildi |
| 3.7, 9 | SMS (sana, summa, qolgan qarz), holat jurnali, xato to'lovni bekor qilmaydi | Faqat Telegram xabar | Eskiz.uz orqali SMS, fonda yuboriladi, 1 marta qayta urinish, `sms_log` + Excel «SMS jurnali». Filial telefoni Rahbar → Filiallarni boshqarish |
| 4.1 | Filial kitoblari: kirim, sotilgan, qoldiq, narx | Qoldiq va narx bor | Har bir daraja uchun kirim / qaytarilgan / sotilgan / qoldiq |
| 4.3 | Sotuv: mavjuddan ko'p sotib bo'lmaydi, narx saqlanadi | Bor | O'zgarmadi (test bor) |
| 4.3, 6 | Bekor qilish — alohida teskari amal, tarix o'chmaydi | Yozuv o'chirilardi | Hamma bekor qilishlar teskari yozuv bilan (asl yozuv «bekor qilingan» deb belgilanadi) |
| 4.4 | Sotuv tarixi, filtrlar | Faqat bugungi | Filialda «🧾 Sotuvlar tarixi»: bugun / shu oy / o'tgan oy / hammasi + Excel |
| 4.5 | Filial o'z qarzi va to'lovlar tarixini ko'radi | Bor | O'zgarmadi |
| 5.1 | Rahbar dashboard, sana bo'yicha statistika | Bor, kunlik statistika yo'q | «📈 Umumiy natija»ga faol filiallar soni va oxirgi 7 kun |
| 5.2 | Filial kesimida tafsilot | Bor | O'zgarmadi |
| 6 | Amallar jurnali (ID, turi, filial, kitob, miqdor, narx, summa, sana, kim, izoh) | Alohida varaqlarda | Excel «Amallar jurnali» varag'i (B-/S-/P- ID lar bilan) |
| 6 | Tuzatish o'chirish emas, korrektirovka bilan | To'lov tuzatish asl yozuvni o'zgartirardi | Tuzatish alohida «fix» yozuvi; asl to'lov o'zgarmaydi |
| 7 | Excel: qarz, ombor (filial kesimida), berish tarixi, to'lovlar (oldingi/keyingi qarz), sotuvlar | Asosan bor | «Filiallar ombori» varag'i, to'lovlarda «Oldingi qarz» ustuni |
| 8 | Telegram hisobot (Excel bilan), qabul qiluvchilar sozlanadi, natija jurnali | Rahbarga matn | Kunlik hisobot + Excel, `REPORT_CHAT_IDS` guruhlariga ham, `report_log` jurnali |
| 10 | Narx o'zgarsa oldingi operatsiyalar o'zgarmaydi | Bor (v6 partiyalar) | O'zgarmadi (test bor) |
| 12 | Avtomatik testlar | Yo'q | `tests/test_acceptance.py` — 3 ta test, TTZ 12-bo'limdagi 14 ta stsenariyni qamraydi |

## Ochiq qarorlar (TTZ 14)
- Markaziy ombor alohida hisoblanadi (bor).
- To'lovni Nazoratchi kiritadi, Rahbar tuzatadi. Filial to'lov kirita olmaydi.
- To'lov usuli (naqd/karta) — hozircha yozilmaydi.
- SMS provayderi: Eskiz.uz. Eskiz'da SMS matni shabloni oldindan tasdiqlangan bo'lishi kerak (`SMS_TEMPLATE`).

## Sinovlar
```bash
pip install -r requirements.txt pytest
python -m pytest -q tests
```
SQLite'da sinalgan. PostgreSQL'da sinab ko'rilmagan.

## v8
- Suv, xo'jalik, konstovar olib tashlandi (TTZ faqat kitoblar haqida).
- Bekor qilish va tuzatish faqat /admin panelida (TTZ 4.3: «faqat huquqli rolda, alohida qaytarish operatsiyasi bilan»).
  Sotuvni, berishni qisman bekor qilish mumkin; har birida sabab majburiy.
