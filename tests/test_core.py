"""Navbat mantiqini Telegramsiz sinash: python -m tests.test_core"""
import os
import tempfile

from app import config, core, db

T = [1_000_000.0]
core.now = lambda: T[0]


def adv(sec):
    T[0] += sec
    core.tick()


def setup():
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    db.connect(path)
    db.run("INSERT OR REPLACE INTO meta(key,value) VALUES ('reset_date', ?)", core.local_date())
    core.outbox.clear()


V5 = (40.3500, 68.9500)        # 5-bo'lim markazi
CITY = (40.4897, 68.7842)      # Guliston bekati
FAR = (40.40, 68.50)           # hech qaysi hududda emas


def mk_driver(tg, name):
    did = core.new_driver(tg, name, f"+99890{tg}", "Cobalt", f"01A{tg}AA")
    db.run("UPDATE drivers SET status='active' WHERE id=?", did)
    return did


def mk_customer(tg):
    db.run("INSERT INTO customers(tg_id, name, phone) VALUES (?,?,?)", tg, f"Mijoz{tg}", f"+99891{tg}")
    return tg


def st(o):
    return core.order(o)["status"]


def main():
    setup()
    a, b, c = mk_driver(1, "Ali"), mk_driver(2, "Bek"), mk_driver(3, "Vali")

    # Hududdan tashqarida navbatga turib bo'lmaydi
    ok, msg = core.join_queue(a, *FAR)
    assert not ok, msg
    # Kim birinchi tursa — birinchi
    assert core.join_queue(a, *V5)[0]; adv(1)
    assert core.join_queue(b, *V5)[0]; adv(1)
    assert core.join_queue(c, *CITY)[0]
    assert core.queue_position(a) == (1, 2) and core.queue_position(b) == (2, 2)
    assert core.qrow(c)["direction"] == "village"

    m1, m2, m3, m4 = (mk_customer(x) for x in (101, 102, 103, 104))
    zone5 = core.zone_of(*V5)["id"]

    # 1) Mijoz → navbatdagi 1-taxiga
    ok, msg, o1 = core.create_order(m1, "city", zone5, 2, 0)
    assert core.order(o1)["driver_id"] == a and st(o1) == "offered"
    # 2-mijoz kutadi (1-taxi javob beryapti, navbat buzilmaydi)
    ok, msg, o2 = core.create_order(m2, "city", zone5, 1, 1)
    assert st(o2) == "searching"
    assert core.accept_offer(a, o1)[0]
    assert core.order(o2)["driver_id"] == a  # endi 2-mijoz ham Aliga
    assert core.accept_offer(a, o2)[0]
    assert core.qrow(a)["seats_taken"] == 3

    # 2) 2 kishilik mijoz — Alida 1 joy qolgan → Bekga o'tadi
    ok, msg, o3 = core.create_order(m3, "city", zone5, 2, 0)
    assert core.order(o3)["driver_id"] == b
    # Bek javob bermadi → timeout → navbatda boshqa taxi yo'q → kutadi
    adv(config.OFFER_TIMEOUT + 1)
    assert st(o3) == "searching" and b in core.excluded_ids(core.order(o3))

    # 3) 1 kishi → Ali (4/4) → "To'ldingizmi?"
    ok, msg, o4 = core.create_order(m4, "city", zone5, 1, 0)
    assert core.order(o4)["driver_id"] == a
    core.accept_offer(a, o4)
    assert core.qrow(a)["state"] == "full_ask"
    # 2 daqiqa javob yo'q → bot o'zi tasdiqlaydi
    adv(config.FULL_TIMEOUT + 1)
    assert core.qrow(a)["state"] == "full"

    # 4) To'la Ali hududdan chiqdi → avtomatik "Oq yo'l", buyurtmalar done
    core.update_location(a, *FAR)
    assert core.qrow(a) is None and st(o1) == "done" and st(o4) == "done"
    assert core.queue_position(b) == (1, 1)

    # 5) Bo'sh Bek hududdan chiqdi → ogohlantirish, qaytdi → saqlandi
    core.update_location(b, *FAR)
    assert core.qrow(b)["warn_at"]
    core.update_location(b, *V5)
    assert core.qrow(b)["warn_at"] is None
    # Yana chiqdi va qaytmadi → 5 daqiqadan keyin navbatdan chiqadi
    core.update_location(b, *FAR)
    adv(config.WARN_TIMEOUT + 1)
    assert core.qrow(b) is None
    # (lokatsiya kelmay qolgan Vali ham shu vaqtda chiqib ketmasligi uchun yangilaymiz)

    # 6) Chegaradan 150 m tashqarida — GPS sakrashi, ogohlantirish yo'q
    d2 = mk_driver(4, "Gani")
    core.join_queue(d2, *V5)
    edge = (40.3500 + (1500 + 150) / 111_000, 68.9500)
    core.update_location(d2, *edge)
    assert core.qrow(d2)["warn_at"] is None

    # o3 kutayotgan edi → Ganiga berildi
    assert core.order(o3)["driver_id"] == d2
    core.accept_offer(d2, o3)
    # Mijoz chiqmadi ×3 → blok
    for i in range(3):
        if i:
            ok, msg, ox = core.create_order(m3, "city", zone5, 1, 0)
            core.accept_offer(d2, ox)
        else:
            ox = o3
        core.noshow(d2, ox)
    assert core.customer(m3)["blocked_until"] > core.now()
    assert not core.create_order(m3, "city", zone5, 1, 0)[0]

    # 7) Mijoz bekor qildi → joy bo'shaydi
    m5 = mk_customer(105)
    ok, msg, o5 = core.create_order(m5, "city", zone5, 2, 0)
    core.accept_offer(d2, o5)
    assert core.qrow(d2)["seats_taken"] == 2
    core.cancel_order(m5)
    assert core.qrow(d2)["seats_taken"] == 0

    # 8) Lokatsiya kelmay qoldi → ogohlantirish → navbatdan chiqarish
    adv(config.STALE_WARN + 1)
    assert core.driver(c)["stale_warned"] == 1
    adv(config.STALE_REMOVE - config.STALE_WARN)
    assert core.qrow(c) is None

    # 9) Ilova holati
    core.join_queue(d2, *V5)
    s = core.driver_state(d2)
    assert s["in_queue"] and s["position"] == 1 and s["events"]

    # 10) Yangi kun — navbat tozalanadi
    core.daily_reset(force=True)
    assert not db.q("SELECT * FROM queue")

    print("✅ Barcha sinovlar o'tdi. Botga ketgan xabarlar:", len(core.outbox))


if __name__ == "__main__":
    main()
