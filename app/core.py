"""Tizimning asosiy mantig'i: hududlar, navbat, buyurtmalarni taqsimlash, taymerlar.

Bu fayl Telegramga ham, veb-serverga ham bog'liq emas. Xabarlar `outbox` ro'yxatiga
yoziladi, bot ularni yuboradi. Haydovchi ilovasi uchun xabarlar `events` jadvaliga yoziladi.
"""
import math
import secrets
import time
from datetime import datetime, timedelta, timezone

from . import config, db

# Botga yuborilishi kerak bo'lgan xabarlar: {"to": tg_id, "text": str, "kb": [[(matn, data)]] | None}
outbox: list[dict] = []

DIR_LABEL = {"city": "Shaharga", "village": "Qishloqqa"}


def now() -> float:
    return time.time()


def fmt_sum(x: int) -> str:
    return f"{x:,}".replace(",", " ")


# ---------------------------------------------------------------- hududlar
def distance_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def zone_of(lat, lon, buffer=0, kind=None):
    """Nuqta qaysi hudud ichida ekanini topadi (bo'lmasa None)."""
    best = None
    for z in db.q("SELECT * FROM zones"):
        if kind and z["kind"] != kind:
            continue
        d = distance_m(lat, lon, z["lat"], z["lon"])
        if d <= z["radius"] + buffer and (best is None or d < best[0]):
            best = (d, z)
    return best[1] if best else None


def zone_name(zone_id) -> str:
    z = db.one("SELECT name FROM zones WHERE id=?", zone_id)
    return z["name"] if z else "?"


def needed_kind(direction):
    # shaharga ketadigan haydovchi qishloqda turadi, qishloqqa ketadigan — shaharda
    return "village" if direction == "city" else "city"


def area_word(direction):
    return "qishloq" if direction == "city" else "shahar"


# ---------------------------------------------------------------- yordamchilar
def driver(driver_id):
    return db.one("SELECT * FROM drivers WHERE id=?", driver_id)


def driver_by_token(token):
    return db.one("SELECT * FROM drivers WHERE token=? AND status='active'", token)


def qrow(driver_id):
    return db.one("SELECT * FROM queue WHERE driver_id=?", driver_id)


def order(oid):
    return db.one("SELECT * FROM orders WHERE id=?", oid)


def customer(tg_id):
    return db.one("SELECT * FROM customers WHERE tg_id=?", tg_id)


def route_text(o) -> str:
    z = zone_name(o["zone_id"])
    return f"{z} → Guliston" if o["direction"] == "city" else f"Guliston → {z}"


def price_text(o) -> str:
    return f"eshikdan eshikkacha, {fmt_sum(config.PRICE_DOOR)} so'mdan (kelishiladi)" if o["door"] \
        else f"oddiy, {fmt_sum(config.PRICE)} so'm"


def event(driver_id, kind, text, kb=None, to_bot=True):
    """Haydovchiga xabar: ilovaga (ovoz bilan) va zaxira sifatida Telegramga."""
    db.run("INSERT INTO events(driver_id, kind, text, created_at) VALUES (?,?,?,?)",
           driver_id, kind, text, now())
    d = driver(driver_id)
    if to_bot and d and d["tg_id"]:
        outbox.append({"to": d["tg_id"], "text": text, "kb": kb})


def tell_customer(tg_id, text, kb=None):
    outbox.append({"to": tg_id, "text": text, "kb": kb})


def tell_admins(text, kb=None):
    for a in config.ADMIN_IDS:
        outbox.append({"to": a, "text": text, "kb": kb})


def excluded_ids(o) -> set[int]:
    return {int(x) for x in (o["excluded"] or "").split(",") if x}


def add_excluded(o, driver_id) -> str:
    ids = excluded_ids(o) | {driver_id}
    return "," + ",".join(str(i) for i in sorted(ids)) + ","


def queue_list(direction):
    return db.q("SELECT * FROM queue WHERE direction=? ORDER BY joined_at", direction)


def queue_position(driver_id):
    r = qrow(driver_id)
    if not r:
        return None, 0
    lst = queue_list(r["direction"])
    ids = [x["driver_id"] for x in lst]
    return ids.index(driver_id) + 1, len(ids)


def free_seats(driver_id) -> int:
    r, d = qrow(driver_id), driver(driver_id)
    return (d["seats"] - r["seats_taken"]) if (r and d) else 0


# ---------------------------------------------------------------- haydovchi ro'yxati
def new_driver(tg_id, name, phone, car, plate):
    old = db.one("SELECT * FROM drivers WHERE tg_id=?", tg_id)
    if old:
        db.run("UPDATE drivers SET name=?, phone=?, car=?, plate=? WHERE id=?", name, phone, car, plate, old["id"])
        return old["id"]
    return db.run("INSERT INTO drivers(tg_id, name, phone, car, plate, token, status, created_at) "
                  "VALUES (?,?,?,?,?,?, 'pending', ?)", tg_id, name, phone, car, plate,
                  secrets.token_urlsafe(16), now())


def driver_link(d) -> str:
    return f"{config.BASE_URL}/d/{d['token']}"


# ---------------------------------------------------------------- navbat
def join_queue(driver_id, lat, lon):
    d = driver(driver_id)
    if not d or d["status"] != "active":
        return False, "Siz hali tasdiqlanmagansiz."
    set_location(driver_id, lat, lon)
    if qrow(driver_id):
        pos, total = queue_position(driver_id)
        return True, f"Siz allaqachon navbatdasiz: {pos}-o'rin."
    z = zone_of(lat, lon)
    if not z:
        return False, "Siz hech qaysi bekat hududida emassiz. Qishloq yoki Guliston bekatiga keling."
    direction = "city" if z["kind"] == "village" else "village"
    db.run("INSERT INTO queue(driver_id, direction, zone_id, joined_at) VALUES (?,?,?,?)",
           driver_id, direction, z["id"], now())
    pos, total = queue_position(driver_id)
    event(driver_id, "info", f"Navbatga qo'shildingiz. {DIR_LABEL[direction]} yo'nalishi, {pos}-o'rin.", to_bot=False)
    dispatch_all()
    return True, f"{DIR_LABEL[direction]} navbati: {pos}-o'rin."


def release_driver_orders(driver_id, reason_text):
    """Haydovchi navbatdan chiqsa — unga berilgan, lekin hali olib ketilmagan mijozlarni qaytaradi."""
    for o in db.q("SELECT * FROM orders WHERE driver_id=? AND status IN ('offered','accepted')", driver_id):
        db.run("UPDATE orders SET status='searching', driver_id=NULL, excluded=?, notified_wait=0 WHERE id=?",
               add_excluded(o, driver_id), o["id"])
        if o["status"] == "accepted":
            tell_customer(o["customer_id"], f"⚠️ {reason_text} Sizga boshqa taxi qidirilmoqda...")


def leave_queue(driver_id, reason="Navbatdan chiqdingiz."):
    if not qrow(driver_id):
        return
    db.run("DELETE FROM queue WHERE driver_id=?", driver_id)
    release_driver_orders(driver_id, "Haydovchi navbatdan chiqdi.")
    event(driver_id, "info", reason)
    dispatch_all()


def depart(driver_id, reason="Oq yo'l! Reys yopildi."):
    """Haydovchi mijozlarni olib jo'nadi."""
    if not qrow(driver_id):
        return
    db.run("UPDATE orders SET status='done', finished_at=? WHERE driver_id=? AND status='accepted'", now(), driver_id)
    # javob kutilayotgan taklif bo'lsa — boshqa taxiga
    for o in db.q("SELECT * FROM orders WHERE driver_id=? AND status='offered'", driver_id):
        db.run("UPDATE orders SET status='searching', driver_id=NULL, excluded=? WHERE id=?",
               add_excluded(o, driver_id), o["id"])
    db.run("DELETE FROM queue WHERE driver_id=?", driver_id)
    event(driver_id, "info", reason)
    dispatch_all()


def set_location(driver_id, lat, lon):
    db.run("UPDATE drivers SET last_lat=?, last_lon=?, last_loc_at=?, stale_warned=0 WHERE id=?",
           lat, lon, now(), driver_id)


def update_location(driver_id, lat, lon):
    set_location(driver_id, lat, lon)
    r = qrow(driver_id)
    if not r:
        return
    kind = needed_kind(r["direction"])
    inside = zone_of(lat, lon, buffer=config.BOUNDARY_BUFFER, kind=kind)
    word = area_word(r["direction"])
    if inside:
        if inside["id"] != r["zone_id"]:
            db.run("UPDATE queue SET zone_id=? WHERE driver_id=?", inside["id"], driver_id)
        if r["warn_at"]:
            db.run("UPDATE queue SET warn_at=NULL WHERE driver_id=?", driver_id)
            event(driver_id, "info", "Hududga qaytdingiz. Navbatingiz saqlandi.")
        return
    # hududdan tashqarida
    if r["state"] in ("full", "full_ask") and r["seats_taken"] > 0:
        depart(driver_id, f"Siz {word} hududidan chiqdingiz. Oq yo'l!")
        return
    if not r["warn_at"]:
        db.run("UPDATE queue SET warn_at=? WHERE driver_id=?", now(), driver_id)
        mins = config.WARN_TIMEOUT // 60
        if r["seats_taken"] > 0:
            txt = f"Siz {word} hududidan chiqdingiz. Jo'nadingizmi? {mins} daqiqada javob bo'lmasa, reys yopiladi."
            kb = [[("✅ Ha, jo'nadim", "w:cancel"), ("↩️ Yo'q, qaytyapman", "w:back")]]
        else:
            txt = f"Siz {word} hududidan chiqdingiz. Navbatingiz bekor qilinsinmi? {mins} daqiqada qaytmasangiz, bekor bo'ladi."
            kb = [[("✅ Ha, bekor qilish", "w:cancel"), ("↩️ Yo'q, qaytyapman", "w:back")]]
        event(driver_id, "warn", txt, kb)


def answer_warn(driver_id, action):
    r = qrow(driver_id)
    if not r or not r["warn_at"]:
        return "Savol eskirgan."
    if action == "cancel":
        if r["seats_taken"] > 0:
            depart(driver_id)
            return "Reys yopildi. Oq yo'l!"
        leave_queue(driver_id, "Navbatingiz bekor qilindi.")
        return "Navbatingiz bekor qilindi."
    left = int(config.WARN_TIMEOUT - (now() - r["warn_at"])) // 60 + 1
    return f"Yaxshi. {left} daqiqa ichida hududga qayting, aks holda navbat bekor bo'ladi."


def adjust_seats(driver_id, delta):
    """Haydovchi band joylar sonini qo'lda to'g'rilaydi (masalan, yo'ldan olgan yo'lovchi)."""
    r, d = qrow(driver_id), driver(driver_id)
    if not r:
        return
    taken = max(0, min(d["seats"], r["seats_taken"] + delta))
    state = r["state"]
    if taken < d["seats"] and state in ("full", "full_ask"):
        state = "open"
    db.run("UPDATE queue SET seats_taken=?, state=? WHERE driver_id=?", taken, state, driver_id)
    if taken >= d["seats"] and state == "open":
        ask_full(driver_id)
    dispatch_all()


def ask_full(driver_id):
    db.run("UPDATE queue SET state='full_ask', full_ask_at=? WHERE driver_id=?", now(), driver_id)
    event(driver_id, "full_ask", "Mashinangiz to'ldimi? 2 daqiqada javob bermasangiz, bot o'zi tasdiqlaydi.",
          [[("✅ Ha, to'ldim", "f:yes"), ("➖ Yo'q, joy bor", "f:no")]])


def answer_full(driver_id, yes: bool):
    r = qrow(driver_id)
    if not r or r["state"] != "full_ask":
        return "Savol eskirgan."
    if yes:
        db.run("UPDATE queue SET state='full' WHERE driver_id=?", driver_id)
        event(driver_id, "info", "Tasdiqlandi. Yangi mijozlar keyingi taxiga beriladi. Yo'lga chiqishingiz mumkin.",
              to_bot=False)
        dispatch_all()
        return "Tasdiqlandi. Oq yo'l!"
    db.run("UPDATE queue SET state='open' WHERE driver_id=?", driver_id)
    return "Yaxshi. Bo'sh joylar sonini ilovada − tugmasi bilan to'g'rilang."


# ---------------------------------------------------------------- buyurtmalar
def active_order(customer_id):
    return db.one("SELECT * FROM orders WHERE customer_id=? AND status IN ('searching','offered','accepted') "
                  "ORDER BY id DESC LIMIT 1", customer_id)


def create_order(customer_id, direction, zone_id, people, door):
    c = customer(customer_id)
    if not c or not c["phone"]:
        return False, "Avval telefon raqamingizni yuboring.", None
    if c["blocked_until"] and c["blocked_until"] > now():
        until = datetime.fromtimestamp(c["blocked_until"], timezone(timedelta(hours=config.TZ_OFFSET_HOURS)))
        return False, f"Siz {until:%d.%m %H:%M} gacha bloklangansiz (bir necha marta taxiga chiqmagansiz).", None
    if active_order(customer_id):
        return False, "Sizda faol buyurtma bor. Avval uni bekor qiling.", None
    oid = db.run("INSERT INTO orders(customer_id, direction, zone_id, people, door, status, created_at) "
                 "VALUES (?,?,?,?,?, 'searching', ?)", customer_id, direction, zone_id, people, door, now())
    dispatch(order(oid))
    o = order(oid)
    if o["status"] == "searching" and not o["notified_wait"]:
        db.run("UPDATE orders SET notified_wait=1 WHERE id=?", oid)
        return True, "⏳ Hozircha bo'sh taxi yo'q. Taxi navbatga turishi bilan sizga yuboramiz.", oid
    return True, "🔎 Taxi qidirilmoqda... Haydovchi topilishi bilan xabar beramiz.", oid


def dispatch(o):
    """Buyurtmani navbatdagi birinchi mos taxiga taklif qiladi."""
    if not o or o["status"] != "searching":
        return
    excl = excluded_ids(o)
    for r in queue_list(o["direction"]):
        if r["state"] != "open" or r["driver_id"] in excl:
            continue
        if free_seats(r["driver_id"]) < o["people"]:
            continue
        if db.one("SELECT 1 FROM orders WHERE driver_id=? AND status='offered'", r["driver_id"]):
            return  # navbatdagi taxi boshqa mijozga javob beryapti — navbat buzilmasin, kutamiz
        offer(o, r["driver_id"])
        return


def offer(o, driver_id):
    db.run("UPDATE orders SET status='offered', driver_id=?, offered_at=? WHERE id=?", driver_id, now(), o["id"])
    c = customer(o["customer_id"])
    door = " Eshikdan eshikkacha." if o["door"] else ""
    if o["direction"] == "city":
        say = f"Yangi mijoz! {zone_name(o['zone_id'])}dan {o['people']} kishi, shaharga.{door}"
    else:
        say = f"Yangi mijoz! {o['people']} kishi, {zone_name(o['zone_id'])}ga.{door}"
    text = (f"{say}\n📍 {route_text(o)}\n👥 {o['people']} kishi\n💰 {price_text(o)}\n"
            f"📞 {c['phone']} ({c['name'] or 'mijoz'})\n"
            f"Qo'ng'iroq qilib kelishing. {config.OFFER_TIMEOUT} soniyada javob bering.")
    event(driver_id, "offer", text, [[("✅ Mijozni oldim", f"o:a:{o['id']}"), ("❌ Olmadim", f"o:d:{o['id']}")]])


def dispatch_all():
    for o in db.q("SELECT * FROM orders WHERE status='searching' ORDER BY created_at"):
        dispatch(order(o["id"]))


def accept_offer(driver_id, oid):
    o = order(oid)
    if not o or o["status"] != "offered" or o["driver_id"] != driver_id:
        return False, "Bu taklif eskirgan."
    r, d = qrow(driver_id), driver(driver_id)
    if not r:
        return False, "Siz navbatda emassiz."
    db.run("UPDATE orders SET status='accepted' WHERE id=?", oid)
    taken = r["seats_taken"] + o["people"]
    db.run("UPDATE queue SET seats_taken=? WHERE driver_id=?", taken, driver_id)
    tell_customer(o["customer_id"],
                  f"✅ Taxi topildi!\n🚕 {d['car']} {d['plate']}\n👤 {d['name']}\n📞 {d['phone']}\n"
                  f"📍 {route_text(o)}\nHaydovchi siz bilan bog'lanadi.",
                  [[("❌ Bekor qilish", "c:cancel")]])
    if taken >= d["seats"]:
        ask_full(driver_id)
    dispatch_all()
    return True, f"Mijoz qabul qilindi. Band joylar: {taken}/{d['seats']}."


def decline_offer(driver_id, oid, timeout=False):
    o = order(oid)
    if not o or o["status"] != "offered" or o["driver_id"] != driver_id:
        return False, "Bu taklif eskirgan."
    db.run("UPDATE orders SET status='searching', driver_id=NULL, excluded=? WHERE id=?",
           add_excluded(o, driver_id), oid)
    if timeout:
        event(driver_id, "info", "Javob bermadingiz. Mijoz keyingi taxiga berildi.")
    dispatch_all()
    o = order(oid)
    if o["status"] == "searching" and not o["notified_wait"]:
        db.run("UPDATE orders SET notified_wait=1 WHERE id=?", oid)
        tell_customer(o["customer_id"], "⏳ Hozircha bo'sh taxi yo'q. Taxi navbatga turishi bilan sizga yuboramiz.")
    return True, "Mijoz keyingi taxiga berildi."


def cancel_order(customer_id):
    o = active_order(customer_id)
    if not o:
        return "Sizda faol buyurtma yo'q."
    db.run("UPDATE orders SET status='cancelled', finished_at=? WHERE id=?", now(), o["id"])
    if o["status"] == "accepted" and o["driver_id"]:
        r = qrow(o["driver_id"])
        if r:
            state = "open" if r["state"] in ("full", "full_ask") else r["state"]
            db.run("UPDATE queue SET seats_taken=MAX(0, seats_taken-?), state=? WHERE driver_id=?",
                   o["people"], state, o["driver_id"])
        event(o["driver_id"], "info", f"Mijoz bekor qildi: {route_text(o)}, {o['people']} kishi. Joy bo'shadi.")
    elif o["status"] == "offered" and o["driver_id"]:
        event(o["driver_id"], "info", "Mijoz buyurtmani bekor qildi.")
    dispatch_all()
    return "Buyurtma bekor qilindi."


def noshow(driver_id, oid):
    o = order(oid)
    if not o or o["status"] != "accepted" or o["driver_id"] != driver_id:
        return "Bu buyurtma topilmadi."
    db.run("UPDATE orders SET status='noshow', finished_at=? WHERE id=?", now(), oid)
    r = qrow(driver_id)
    if r:
        state = "open" if r["state"] in ("full", "full_ask") else r["state"]
        db.run("UPDATE queue SET seats_taken=MAX(0, seats_taken-?), state=? WHERE driver_id=?",
               o["people"], state, driver_id)
    c = customer(o["customer_id"])
    n = (c["noshows"] or 0) + 1
    if n >= config.NOSHOW_LIMIT:
        db.run("UPDATE customers SET noshows=0, blocked_until=? WHERE tg_id=?",
               now() + config.NOSHOW_BLOCK_DAYS * 86400, o["customer_id"])
        tell_customer(o["customer_id"], f"⛔ Siz {config.NOSHOW_LIMIT} marta taxiga chiqmadingiz. "
                                        f"{config.NOSHOW_BLOCK_DAYS} kunga bloklandingiz.")
    else:
        db.run("UPDATE customers SET noshows=? WHERE tg_id=?", n, o["customer_id"])
        tell_customer(o["customer_id"], f"⚠️ Haydovchi sizni kutdi, lekin chiqmadingiz. Ogohlantirish {n}/"
                                        f"{config.NOSHOW_LIMIT}. {config.NOSHOW_LIMIT} martadan keyin bloklanasiz.")
    dispatch_all()
    return "Belgilandi. Joy bo'shadi."


# ---------------------------------------------------------------- taymerlar
def tick():
    t = now()
    # 1) javobsiz takliflar
    for o in db.q("SELECT * FROM orders WHERE status='offered' AND offered_at < ?", t - config.OFFER_TIMEOUT):
        decline_offer(o["driver_id"], o["id"], timeout=True)
    # 2) "To'ldingizmi?" savoliga javob bo'lmadi — bot o'zi tasdiqlaydi
    for r in db.q("SELECT * FROM queue WHERE state='full_ask' AND full_ask_at < ?", t - config.FULL_TIMEOUT):
        db.run("UPDATE queue SET state='full' WHERE driver_id=?", r["driver_id"])
        event(r["driver_id"], "info", "Javob bo'lmadi — bot o'zi tasdiqladi. Yangi mijozlar keyingi taxiga beriladi.")
    # 3) hududdan chiqib, qaytmaganlar
    for r in db.q("SELECT * FROM queue WHERE warn_at IS NOT NULL AND warn_at < ?", t - config.WARN_TIMEOUT):
        if r["seats_taken"] > 0:
            depart(r["driver_id"], "Hududga qaytmadingiz — reys yopildi. Oq yo'l!")
        else:
            leave_queue(r["driver_id"], "Hududga qaytmadingiz — navbatingiz bekor qilindi.")
    # 4) lokatsiya kelmay qolganlar
    for r in db.q("SELECT q.*, d.last_loc_at, d.stale_warned FROM queue q JOIN drivers d ON d.id=q.driver_id"):
        age = t - (r["last_loc_at"] or 0)
        if age > config.STALE_REMOVE:
            if r["seats_taken"] > 0:
                depart(r["driver_id"], "Lokatsiya kelmadi — reys yopildi.")
            else:
                leave_queue(r["driver_id"], "Lokatsiya kelmadi — navbatdan chiqarildingiz. Qaytadan navbatga turing.")
        elif age > config.STALE_WARN and not r["stale_warned"]:
            db.run("UPDATE drivers SET stale_warned=1 WHERE id=?", r["driver_id"])
            event(r["driver_id"], "warn", "Lokatsiyangiz kelmayapti! Ilovani oching va internetni tekshiring, "
                                          "aks holda navbatdan chiqarilasiz.")
    # 5) uzoq kutib, taxi topilmagan buyurtmalar
    for o in db.q("SELECT * FROM orders WHERE status='searching' AND created_at < ?", t - config.ORDER_EXPIRE):
        db.run("UPDATE orders SET status='expired', finished_at=? WHERE id=?", t, o["id"])
        tell_customer(o["customer_id"], "😔 Afsuski, taxi topilmadi. Buyurtma bekor qilindi. Qaytadan urinib ko'ring.")
    # 6) yangi kun — navbat tozalanadi
    daily_reset()
    dispatch_all()


def local_date() -> str:
    return datetime.now(timezone(timedelta(hours=config.TZ_OFFSET_HOURS))).strftime("%Y-%m-%d")


def daily_reset(force=False):
    today = local_date()
    row = db.one("SELECT value FROM meta WHERE key='reset_date'")
    if row and row["value"] == today and not force:
        return
    db.run("INSERT OR REPLACE INTO meta(key, value) VALUES ('reset_date', ?)", today)
    if not row and not force:
        return  # birinchi ishga tushish
    for r in db.q("SELECT driver_id FROM queue"):
        event(r["driver_id"], "info", "Yangi kun: navbat yangilandi. Qaytadan navbatga turing.")
    db.run("DELETE FROM queue")
    for o in db.q("SELECT * FROM orders WHERE status IN ('searching','offered')"):
        db.run("UPDATE orders SET status='expired', finished_at=? WHERE id=?", now(), o["id"])
        tell_customer(o["customer_id"], "Kun yakunlandi, buyurtmangiz bekor qilindi.")
    db.run("UPDATE orders SET status='done', finished_at=? WHERE status='accepted'", now())


# ---------------------------------------------------------------- ilova uchun holat
def driver_state(driver_id, after_event=0):
    d, r, t = driver(driver_id), qrow(driver_id), now()
    st = {
        "driver": {"name": d["name"], "car": d["car"], "plate": d["plate"], "seats": d["seats"]},
        "in_queue": bool(r), "price": config.PRICE, "price_door": config.PRICE_DOOR,
    }
    if d["last_lat"] is not None:
        z = zone_of(d["last_lat"], d["last_lon"])
        st["here"] = z["name"] if z else None
        st["loc_age"] = int(t - (d["last_loc_at"] or 0))
    if r:
        pos, total = queue_position(driver_id)
        st.update({
            "direction": r["direction"], "direction_label": DIR_LABEL[r["direction"]],
            "zone": zone_name(r["zone_id"]), "position": pos, "total": total,
            "seats_taken": r["seats_taken"], "state": r["state"],
            "full_ask_left": max(0, int(config.FULL_TIMEOUT - (t - r["full_ask_at"]))) if r["state"] == "full_ask" else None,
            "warn_left": max(0, int(config.WARN_TIMEOUT - (t - r["warn_at"]))) if r["warn_at"] else None,
            "warn_has_people": r["seats_taken"] > 0, "area": area_word(r["direction"]),
        })
    off = db.one("SELECT * FROM orders WHERE driver_id=? AND status='offered'", driver_id)
    if off:
        c = customer(off["customer_id"])
        st["offer"] = {"id": off["id"], "route": route_text(off), "people": off["people"], "door": off["door"],
                       "phone": c["phone"], "name": c["name"],
                       "left": max(0, int(config.OFFER_TIMEOUT - (t - off["offered_at"])))}
    acc = db.q("SELECT * FROM orders WHERE driver_id=? AND status='accepted' ORDER BY id", driver_id)
    st["passengers"] = [{"id": o["id"], "route": route_text(o), "people": o["people"], "door": o["door"],
                         "phone": customer(o["customer_id"])["phone"], "name": customer(o["customer_id"])["name"]}
                        for o in acc]
    ev = db.q("SELECT * FROM events WHERE driver_id=? AND id>? ORDER BY id", driver_id, after_event)
    st["events"] = [{"id": e["id"], "kind": e["kind"], "text": e["text"]} for e in ev[-20:]]
    last = db.one("SELECT MAX(id) m FROM events WHERE driver_id=?", driver_id)
    st["last_event"] = last["m"] or 0
    return st
