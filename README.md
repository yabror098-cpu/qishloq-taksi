# 🚕 Qishloq taksi — demo

Tizim ikki qismdan iborat va ikkalasi bitta serverda ishlaydi:

- **Telegram bot** mijozlar (yo'lovchilar), haydovchilarni ro'yxatga olish va admin uchun.
- **Haydovchi ilovasi** telefonda ochiladigan veb-ilova. U ovoz bilan ogohlantiradi va lokatsiyani o'zi yuboradi.

## Qanday ishlaydi

1. Haydovchi bekatga keladi va ilovada **«Navbatga turish»** ni bosadi. Ilova uning hududda ekanini GPS orqali tekshiradi. Kim birinchi tursa, navbatda o'sha birinchi bo'ladi.
2. Mijoz botda **🏙 Shaharga** yoki **🏡 Qishloqqa** tugmasini bosadi. Keyin raqamini yuboradi, bo'limni, kishilar sonini va tarifni tanlaydi.
3. Buyurtma navbatdagi birinchi mos taxiga boradi. Ilova **"Yangi mijoz!"** deb ovoz chiqaradi va mijozning raqamini ko'rsatadi. Haydovchiga javob berish uchun 90 soniya beriladi: **Mijozni oldim** yoki **Olmadim**. Javob bo'lmasa, mijoz keyingi taxiga o'tadi.
4. Taxida joy yetmasa (masalan, 3 kishilik mijoz kelgan, 2 ta joy bo'sh), mijoz to'g'ridan-to'g'ri keyingi taxiga beriladi.
5. 4 ta joy to'lganda ilova **"Mashina to'ldimi?"** deb so'raydi. 2 daqiqada javob bo'lmasa, bot o'zi tasdiqlaydi va yangi mijozlar keyingi taxiga boradi.
6. Haydovchi hududdan chiqsa:
   - mashina to'la bo'lsa: **"Oq yo'l!"**, reys avtomatik yopiladi;
   - bo'sh bo'lsa: **"Navbat bekor qilinsinmi?"** deb so'raladi. 5 daqiqada qaytmasa, navbat bekor bo'ladi.
   - GPS sakrashiga qarshi chegaradan keyin yana 200 m zaxira masofa bor.
7. Lokatsiya 5 daqiqa kelmasa, haydovchi ogohlantiriladi. 10 daqiqa kelmasa, navbatdan chiqariladi.
8. Mijoz 3 marta taxiga chiqmasa (haydovchi **«Chiqmadi»** ni bossa), u 3 kunga bloklanadi.
9. Har kuni kechasi soat 00:00 da navbat tozalanadi.

Haydovchi ilovasiz ham ishlay oladi: botga **jonli lokatsiya** yuborsa, navbatga turadi va tugmalar botda keladi.

## Ishga tushirish (Railway)

1. @BotFather'dan yangi bot oching va tokenni oling.
2. O'z Telegram ID'ingizni bilib oling. Buning uchun botni ishga tushirgach, unga `/admin` deb yozing, bot ID'ingizni ko'rsatadi.
3. Bu papkani GitHub'ga yuklang. Railway'da **New Project → Deploy from GitHub** ni tanlang.
4. **Variables** bo'limiga `.env.example` dagi qiymatlarni kiriting:
   - `BOT_TOKEN`: bot tokeni;
   - `BASE_URL`: Railway bergan manzil (**Settings → Generate Domain**);
   - `ADMIN_IDS`: sizning Telegram ID'ingiz;
   - `DB_PATH=/data/taksi.db` va **Volume** qo'shing, mount path `/data` bo'lsin. Aks holda har deploy qilganda ma'lumotlar o'chib ketadi.
   - `DEMO=1` qo'yilsa, ilovada **"🧪 Sinov mijoz"** tugmasi chiqadi. Bu bitta telefon bilan sinash uchun. Haqiqiy ishga tushirganda `DEMO=0` qiling.

Kompyuterda sinash uchun:
```
pip install -r requirements.txt
BOT_TOKEN=... ADMIN_IDS=... DEMO=1 uvicorn app.main:app --port 8000
```

## Birinchi sozlash (admin)

1. `/zonalar` buyrug'i bilan hududlar ro'yxatini ko'rasiz. **Boshlang'ich koordinatalar taxminiy!**
2. `/zona 1` deb yozing, keyin 5-bo'lim markazidan lokatsiya yuboring. Xuddi shunday 6, 7, 8-bo'limlar va Guliston bekati uchun ham qiling.
3. Radiusni `/radius 1 1500` bilan o'zgartirasiz (metrda). Bo'limlar orasi 3–4 km bo'lsa, 1500–2000 m yetadi.
4. Haydovchi botda **«🚕 Haydovchiman»** orqali ariza beradi. Siz **✅ Tasdiqlash** ni bosasiz va unga ilova havolasi boradi.

Boshqa buyruqlar: `/navbat`, `/haydovchilar`, `/bloklash ID`, `/ochish ID`, `/statistika`.

## Haydovchi telefonida

- Havolani **Chrome**'da oching va menyudan **«Bosh ekranga qo'shish»** ni tanlang.
- **«Ishni boshlash»** ni bosing va lokatsiyaga ruxsat bering.
- Ilova ochiq turganda ekran o'chmaydi. Ovozli xabarlar shu holatda ishlaydi.

## Demo cheklovlari

- Bu veb-ilova. Telefon qulflansa yoki boshqa ilovaga o'tilsa, brauzer GPS va ovozni to'xtatadi. Shuning uchun haydovchi navbatda turganda ilova ekranda ochiq tursin. Fonda to'liq ishlashi uchun keyingi bosqichda shu ilovani Android APK'ga o'giramiz (Capacitor + fonda GPS).
- Ovoz telefondagi matnni o'qish tizimi orqali chiqadi. O'zbek ovozi bo'lmasa, turk yoki rus ovozi ishlatiladi. Bundan tashqari, kuchli signal va tebranish ham bor.
- Hozircha faqat lotin yozuvida.

## Fayllar

- `app/core.py`: navbat va buyurtma mantig'i (asosiy qism)
- `app/bot.py`: Telegram bot
- `app/main.py`: server va haydovchi API
- `app/static/driver.html`: haydovchi ilovasi
- `app/config.py`: narxlar, vaqtlar, hududlar
- `tests/test_core.py`: mantiq sinovlari (`python -m tests.test_core`)
