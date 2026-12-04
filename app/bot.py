"""Telegram bot: mijozlar, haydovchilarni ro'yxatga olish, admin."""
import asyncio
import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
                           Message, ReplyKeyboardMarkup, ReplyKeyboardRemove)

from . import config, core, db

log = logging.getLogger("bot")
router = Router()

BTN_CITY, BTN_VILLAGE, BTN_MY, BTN_DRIVER = "🏙 Shaharga", "🏡 Qishloqqa", "📋 Buyurtmam", "🚕 Haydovchiman"


class Reg(StatesGroup):
    name = State()
    car = State()
    plate = State()
    phone = State()


class Cust(StatesGroup):
    phone = State()


class AdminZone(StatesGroup):
    loc = State()


def main_kb():
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text=BTN_CITY), KeyboardButton(text=BTN_VILLAGE)],
        [KeyboardButton(text=BTN_MY), KeyboardButton(text=BTN_DRIVER)],
    ])


def contact_kb():
    return ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True, keyboard=[
        [KeyboardButton(text="📞 Raqamni yuborish", request_contact=True)]])


def ikb(rows):
    out = []
    for row in rows:
        r = []
        for text, data in row:
            if data.startswith("url:"):
                r.append(InlineKeyboardButton(text=text, url=data[4:]))
            else:
                r.append(InlineKeyboardButton(text=text, callback_data=data))
        out.append(r)
    return InlineKeyboardMarkup(inline_keyboard=out)


def is_admin(uid):
    return uid in config.ADMIN_IDS


def active_driver(uid):
    return db.one("SELECT * FROM drivers WHERE tg_id=? AND status='active'", uid)


# ================================================================ mijoz
@router.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    d = active_driver(m.from_user.id)
    if d:
        await m.answer(f"Assalomu alaykum, {d['name']}! Haydovchi ilovangiz:",
                       reply_markup=ikb([[("📱 Ilovani ochish", "url:" + core.driver_link(d))]]))
    await m.answer("🚕 Qishloq taksi xizmati\n\nQayerga borasiz?", reply_markup=main_kb())


async def ask_zone(m: Message, direction):
    zones = db.q("SELECT * FROM zones WHERE kind='village' ORDER BY id")
    title = "Qaysi bo'limdan chiqasiz?" if direction == "city" else "Qaysi bo'limga borasiz?"
    rows, row = [], []
    for z in zones:
        row.append((z["name"], f"z:{direction}:{z['id']}"))
        if len(row) == 2:
            rows.append(row); row = []
    if row:
        rows.append(row)
    await m.answer(f"{'🏙 Shaharga' if direction == 'city' else '🏡 Qishloqqa'}\n{title}", reply_markup=ikb(rows))


@router.message(F.text.in_({BTN_CITY, BTN_VILLAGE}))
async def choose_dir(m: Message, state: FSMContext):
    direction = "city" if m.text == BTN_CITY else "village"
    c = core.customer(m.from_user.id)
    if not c or not c["phone"]:
        await state.set_state(Cust.phone)
        await state.update_data(direction=direction)
        await m.answer("Haydovchi siz bilan bog'lanishi uchun telefon raqamingizni yuboring 👇",
                       reply_markup=contact_kb())
        return
    await ask_zone(m, direction)


@router.message(Cust.phone, F.contact)
async def got_phone(m: Message, state: FSMContext):
    if m.contact.user_id != m.from_user.id:
        await m.answer("Iltimos, o'z raqamingizni tugma orqali yuboring.", reply_markup=contact_kb())
        return
    db.run("INSERT INTO customers(tg_id, name, phone) VALUES (?,?,?) "
           "ON CONFLICT(tg_id) DO UPDATE SET name=excluded.name, phone=excluded.phone",
           m.from_user.id, m.from_user.first_name, normalize(m.contact.phone_number))
    data = await state.get_data()
    await state.clear()
    await m.answer("✅ Raqam saqlandi.", reply_markup=main_kb())
    await ask_zone(m, data.get("direction", "city"))


@router.message(Cust.phone)
async def got_phone_bad(m: Message):
    await m.answer("Pastdagi «📞 Raqamni yuborish» tugmasini bosing.", reply_markup=contact_kb())


def normalize(phone: str) -> str:
    return phone if phone.startswith("+") else "+" + phone


@router.callback_query(F.data.startswith("z:"))
async def cb_zone(cq: CallbackQuery):
    _, direction, zid = cq.data.split(":")
    rows = [[("1 kishi", f"p:{direction}:{zid}:1"), ("2 kishi", f"p:{direction}:{zid}:2")],
            [("3 kishi", f"p:{direction}:{zid}:3"), ("4 kishi", f"p:{direction}:{zid}:4")]]
    await cq.message.edit_text(f"📍 {core.zone_name(int(zid))}\nNecha kishisiz?", reply_markup=ikb(rows))
    await cq.answer()


@router.callback_query(F.data.startswith("p:"))
async def cb_people(cq: CallbackQuery):
    _, direction, zid, n = cq.data.split(":")
    rows = [[(f"🚕 Oddiy — {core.fmt_sum(config.PRICE)} so'm", f"t:{direction}:{zid}:{n}:0")],
            [(f"🏠 Eshikdan eshikkacha — {core.fmt_sum(config.PRICE_DOOR)} so'mdan", f"t:{direction}:{zid}:{n}:1")]]
    await cq.message.edit_text(f"📍 {core.zone_name(int(zid))}, 👥 {n} kishi\nTarifni tanlang:\n"
                               "(Eshikdan eshikkacha narxi haydovchi bilan kelishiladi)", reply_markup=ikb(rows))
    await cq.answer()


@router.callback_query(F.data.startswith("t:"))
async def cb_tariff(cq: CallbackQuery):
    _, direction, zid, n, door = cq.data.split(":")
    ok, msg, oid = core.create_order(cq.from_user.id, direction, int(zid), int(n), int(door))
    if ok:
        o = core.order(oid)
        text = f"📍 {core.route_text(o)}\n👥 {n} kishi\n💰 {core.price_text(o)}\n\n{msg}"
        await cq.message.edit_text(text, reply_markup=ikb([[("❌ Bekor qilish", "c:cancel")]]))
    else:
        await cq.message.edit_text(msg)
    await cq.answer()
    await flush(cq.bot)


@router.message(F.text == BTN_MY)
async def my_order(m: Message):
    o = core.active_order(m.from_user.id)
    if not o:
        await m.answer("Sizda faol buyurtma yo'q.")
        return
    status = {"searching": "🔎 Taxi qidirilmoqda", "offered": "🔎 Haydovchi javobini kutyapmiz",
              "accepted": "✅ Taxi topildi"}[o["status"]]
    text = f"📍 {core.route_text(o)}\n👥 {o['people']} kishi\n{status}"
    if o["status"] == "accepted":
        d = core.driver(o["driver_id"])
        text += f"\n🚕 {d['car']} {d['plate']}\n👤 {d['name']}\n📞 {d['phone']}"
    await m.answer(text, reply_markup=ikb([[("❌ Bekor qilish", "c:cancel")]]))


@router.callback_query(F.data == "c:cancel")
async def cb_cancel(cq: CallbackQuery):
    msg = core.cancel_order(cq.from_user.id)
    await cq.message.edit_reply_markup(reply_markup=None)
    await cq.message.answer(msg)
    await cq.answer()
    await flush(cq.bot)


# ================================================================ haydovchi ro'yxatdan o'tishi
@router.message(F.text == BTN_DRIVER)
async def driver_entry(m: Message, state: FSMContext):
    d = db.one("SELECT * FROM drivers WHERE tg_id=?", m.from_user.id)
    if d and d["status"] == "active":
        await m.answer("Sizning haydovchi ilovangiz 👇\nUni Chrome'da oching va «Bosh ekranga qo'shish» qiling.",
                       reply_markup=ikb([[("📱 Ilovani ochish", "url:" + core.driver_link(d))]]))
        return
    if d and d["status"] == "pending":
        await m.answer("Arizangiz admin tomonidan ko'rib chiqilmoqda ⏳")
        return
    if d and d["status"] == "blocked":
        await m.answer("Siz bloklangansiz. Admin bilan bog'laning.")
        return
    await state.set_state(Reg.name)
    await m.answer("Haydovchi sifatida ro'yxatdan o'tamiz.\n\n1/4. Ism-familiyangiz:", reply_markup=ReplyKeyboardRemove())


@router.message(Reg.name, F.text)
async def reg_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text.strip())
    await state.set_state(Reg.car)
    await m.answer("2/4. Mashinangiz rusumi va rangi (masalan: Oq Cobalt):")


@router.message(Reg.car, F.text)
async def reg_car(m: Message, state: FSMContext):
    await state.update_data(car=m.text.strip())
    await state.set_state(Reg.plate)
    await m.answer("3/4. Davlat raqami (masalan: 20 A 123 BC):")


@router.message(Reg.plate, F.text)
async def reg_plate(m: Message, state: FSMContext):
    await state.update_data(plate=m.text.strip().upper())
    await state.set_state(Reg.phone)
    await m.answer("4/4. Telefon raqamingizni yuboring 👇", reply_markup=contact_kb())


@router.message(Reg.phone, F.contact)
async def reg_phone(m: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    did = core.new_driver(m.from_user.id, data["name"], normalize(m.contact.phone_number), data["car"], data["plate"])
    await m.answer("✅ Arizangiz adminga yuborildi. Tasdiqlangach, ilova havolasini olasiz.", reply_markup=main_kb())
    d = core.driver(did)
    core.tell_admins(f"🆕 Yangi haydovchi arizasi #{did}\n👤 {d['name']}\n🚕 {d['car']} {d['plate']}\n📞 {d['phone']}",
                     [[("✅ Tasdiqlash", f"ad:ok:{did}"), ("❌ Rad etish", f"ad:no:{did}")]])
    if not config.ADMIN_IDS:
        log.warning("ADMIN_IDS sozlanmagan — haydovchini tasdiqlaydigan odam yo'q!")
    await flush(m.bot)


@router.message(Reg.phone)
async def reg_phone_bad(m: Message):
    await m.answer("Pastdagi «📞 Raqamni yuborish» tugmasini bosing.", reply_markup=contact_kb())


# ================================================================ haydovchi tugmalari (zaxira, ilovasiz)
@router.callback_query(F.data.startswith("o:"))
async def cb_offer(cq: CallbackQuery):
    d = active_driver(cq.from_user.id)
    _, act, oid = cq.data.split(":")
    if not d:
        return await cq.answer("Siz haydovchi emassiz.")
    ok, msg = core.accept_offer(d["id"], int(oid)) if act == "a" else core.decline_offer(d["id"], int(oid))
    await cq.message.edit_reply_markup(reply_markup=None)
    await cq.message.answer(msg)
    await cq.answer()
    await flush(cq.bot)


@router.callback_query(F.data.startswith("f:"))
async def cb_full(cq: CallbackQuery):
    d = active_driver(cq.from_user.id)
    if d:
        msg = core.answer_full(d["id"], cq.data == "f:yes")
        await cq.message.edit_reply_markup(reply_markup=None)
        await cq.message.answer(msg)
    await cq.answer()
    await flush(cq.bot)


@router.callback_query(F.data.startswith("w:"))
async def cb_warn(cq: CallbackQuery):
    d = active_driver(cq.from_user.id)
    if d:
        msg = core.answer_warn(d["id"], cq.data[2:])
        await cq.message.edit_reply_markup(reply_markup=None)
        await cq.message.answer(msg)
    await cq.answer()
    await flush(cq.bot)


# Haydovchi ilovasiz ham ishlay oladi: botga JONLI lokatsiya yuborsa, navbatga turadi
@router.message(F.location)
@router.edited_message(F.location)
async def driver_location(m: Message, state: FSMContext):
    if await state.get_state() == AdminZone.loc.state:
        return await admin_zone_loc(m, state)
    d = active_driver(m.from_user.id)
    if not d:
        return
    lat, lon = m.location.latitude, m.location.longitude
    if core.qrow(d["id"]):
        core.update_location(d["id"], lat, lon)
    elif m.edit_date is None:  # yangi yuborilgan lokatsiya — navbatga turish
        if not m.location.live_period:
            await m.answer("Iltimos, JONLI lokatsiya yuboring (📎 → Joylashuv → «Jonli joylashuvni ulashish»).")
            return
        ok, msg = core.join_queue(d["id"], lat, lon)
        await m.answer(("✅ " if ok else "❌ ") + msg)
    await flush(m.bot)


# ================================================================ admin
ADMIN_HELP = """🛠 Admin buyruqlari:
/navbat — hozirgi navbatlar
/haydovchilar — haydovchilar ro'yxati
/bloklash ID — haydovchini bloklash
/ochish ID — blokdan chiqarish
/zonalar — hududlar ro'yxati
/zona ID — hudud markazini o'rnatish (keyin lokatsiya yuborasiz)
/radius ID METR — hudud radiusi
/statistika — bugungi statistika"""


@router.message(Command("admin"))
async def admin_help(m: Message):
    if is_admin(m.from_user.id):
        await m.answer(ADMIN_HELP)
    else:
        await m.answer(f"Siz admin emassiz. Sizning ID: {m.from_user.id}")


@router.callback_query(F.data.startswith("ad:"))
async def cb_admin(cq: CallbackQuery):
    if not is_admin(cq.from_user.id):
        return await cq.answer("Faqat admin uchun")
    _, act, did = cq.data.split(":")
    d = core.driver(int(did))
    if act == "ok":
        db.run("UPDATE drivers SET status='active' WHERE id=?", d["id"])
        core.outbox.append({"to": d["tg_id"], "text":
                            "✅ Siz haydovchi sifatida tasdiqlandingiz!\n\nIlovani oching → «Ishni boshlash» → "
                            "bekatga kelganda «Navbatga turish».\nIlovani Chrome'da oching va menyudan "
                            "«Bosh ekranga qo'shish»ni tanlang.",
                            "kb": [[("📱 Ilovani ochish", "url:" + core.driver_link(d))]]})
        await cq.message.edit_text(cq.message.text + "\n\n✅ Tasdiqlandi")
    else:
        db.run("DELETE FROM drivers WHERE id=?", d["id"])
        core.outbox.append({"to": d["tg_id"], "text": "❌ Arizangiz rad etildi.", "kb": None})
        await cq.message.edit_text(cq.message.text + "\n\n❌ Rad etildi")
    await cq.answer()
    await flush(cq.bot)


@router.message(Command("navbat"))
async def admin_queue(m: Message):
    if not is_admin(m.from_user.id):
        return
    out = []
    for direction in ("city", "village"):
        out.append(f"<b>{core.DIR_LABEL[direction]}</b>:")
        lst = core.queue_list(direction)
        for i, r in enumerate(lst, 1):
            d = core.driver(r["driver_id"])
            out.append(f"{i}. {d['name']} ({d['plate']}) — {core.zone_name(r['zone_id'])}, "
                       f"{r['seats_taken']}/{d['seats']}, {r['state']}")
        if not lst:
            out.append("— bo'sh")
    await m.answer("\n".join(out), parse_mode="HTML")


@router.message(Command("haydovchilar"))
async def admin_drivers(m: Message):
    if not is_admin(m.from_user.id):
        return
    rows = db.q("SELECT * FROM drivers ORDER BY id")
    text = "\n".join(f"#{d['id']} {d['name']} — {d['car']} {d['plate']}, {d['phone']} [{d['status']}]" for d in rows)
    await m.answer(text or "Haydovchilar yo'q.")


@router.message(Command("bloklash", "ochish"))
async def admin_block(m: Message):
    if not is_admin(m.from_user.id):
        return
    parts = m.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return await m.answer("Masalan: /bloklash 3")
    did = int(parts[1])
    if m.text.startswith("/bloklash"):
        core.leave_queue(did, "Siz admin tomonidan bloklandingiz.")
        db.run("UPDATE drivers SET status='blocked' WHERE id=?", did)
    else:
        db.run("UPDATE drivers SET status='active' WHERE id=?", did)
    await m.answer("Bajarildi.")
    await flush(m.bot)


@router.message(Command("zonalar"))
async def admin_zones(m: Message):
    if not is_admin(m.from_user.id):
        return
    rows = db.q("SELECT * FROM zones ORDER BY id")
    await m.answer("\n".join(f"#{z['id']} {z['name']} ({z['kind']}) — {z['lat']:.5f}, {z['lon']:.5f}, "
                             f"radius {z['radius']} m" for z in rows))


@router.message(Command("zona"))
async def admin_zone(m: Message, state: FSMContext):
    if not is_admin(m.from_user.id):
        return
    parts = m.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return await m.answer("Masalan: /zona 1\nHudud ID larini /zonalar bilan ko'ring.")
    await state.set_state(AdminZone.loc)
    await state.update_data(zone=int(parts[1]))
    await m.answer(f"{core.zone_name(int(parts[1]))} markaziga turib lokatsiya yuboring "
                   "(yoki 📎 → Joylashuv → xaritadan nuqta tanlang).")


async def admin_zone_loc(m: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    db.run("UPDATE zones SET lat=?, lon=? WHERE id=?", m.location.latitude, m.location.longitude, data["zone"])
    await m.answer(f"✅ {core.zone_name(data['zone'])} markazi saqlandi.")


@router.message(Command("radius"))
async def admin_radius(m: Message):
    if not is_admin(m.from_user.id):
        return
    parts = m.text.split()
    if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
        return await m.answer("Masalan: /radius 1 1500")
    db.run("UPDATE zones SET radius=? WHERE id=?", int(parts[2]), int(parts[1]))
    await m.answer("✅ Saqlandi.")


@router.message(Command("statistika"))
async def admin_stats(m: Message):
    if not is_admin(m.from_user.id):
        return
    since = core.now() - 86400
    rows = db.q("SELECT status, COUNT(*) n, SUM(people) p FROM orders WHERE created_at>? GROUP BY status", since)
    names = {"done": "Yetkazildi", "cancelled": "Bekor qilindi", "noshow": "Mijoz chiqmadi",
             "expired": "Taxi topilmadi", "accepted": "Yo'lda", "searching": "Qidirilmoqda", "offered": "Taklif"}
    text = "📊 So'nggi 24 soat:\n" + "\n".join(f"{names.get(r['status'], r['status'])}: {r['n']} ta ({r['p']} kishi)"
                                                 for r in rows)
    await m.answer(text if rows else "So'nggi 24 soatda buyurtma yo'q.")


# ================================================================ xabarlarni yuborish
_flush_lock = asyncio.Lock()


async def flush(bot: Bot):
    async with _flush_lock:
        while core.outbox:
            item = core.outbox.pop(0)
            if item["to"] <= 0:  # sinov (demo) mijozlari
                continue
            try:
                await bot.send_message(item["to"], item["text"],
                                       reply_markup=ikb(item["kb"]) if item.get("kb") else None)
            except Exception as e:  # foydalanuvchi botni bloklagan bo'lishi mumkin
                log.warning("Xabar yuborilmadi %s: %s", item["to"], e)


async def background(bot: Bot | None):
    while True:
        try:
            core.tick()
            if bot:
                await flush(bot)
            else:
                core.outbox.clear()
        except Exception:
            log.exception("tick xatosi")
        await asyncio.sleep(3)


def build():
    bot = Bot(config.BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    return bot, dp
