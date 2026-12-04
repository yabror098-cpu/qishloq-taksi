"""Server: haydovchi ilovasi (veb) + Telegram bot bitta jarayonda.

Ishga tushirish:  uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from . import config, core, db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")
STATIC = Path(__file__).parent / "static"
_bot = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _bot
    db.connect()
    from . import bot as botmod
    tasks = []
    if config.BOT_TOKEN:
        _bot, dp = botmod.build()
        tasks.append(asyncio.create_task(dp.start_polling(_bot, handle_signals=False)))
        log.info("Telegram bot ishga tushdi")
    else:
        log.warning("BOT_TOKEN yo'q — faqat haydovchi ilovasi ishlaydi (sinov rejimi)")
    tasks.append(asyncio.create_task(botmod.background(_bot)))
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(lifespan=lifespan, title="Qishloq taksi")


async def _flush():
    if _bot:
        from .bot import flush
        await flush(_bot)


def _driver(token):
    d = core.driver_by_token(token)
    if not d:
        raise HTTPException(404, "Haydovchi topilmadi yoki bloklangan")
    return d


class Loc(BaseModel):
    lat: float
    lon: float


class Delta(BaseModel):
    delta: int


# ---------------------------------------------------------------- sahifalar
@app.get("/", response_class=HTMLResponse)
def index():
    return "<h2>🚕 Qishloq taksi serveri ishlayapti</h2><p>Haydovchilar ilovani botdan olgan havola orqali ochadi.</p>"


@app.get("/d/{token}")
def driver_page(token: str):
    _driver(token)
    return FileResponse(STATIC / "driver.html")


@app.get("/manifest/{token}.json")
def manifest(token: str):
    return {
        "name": "Taksi — haydovchi", "short_name": "Taksi", "start_url": f"/d/{token}",
        "display": "standalone", "background_color": "#111827", "theme_color": "#facc15",
        "icons": [{"src": "/static/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}],
    }


@app.get("/static/{name}")
def static(name: str):
    p = (STATIC / name).resolve()
    if p.parent != STATIC.resolve() or not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.get("/sw.js")
def sw():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript")


# ---------------------------------------------------------------- haydovchi API
@app.get("/api/d/{token}/state")
def state(token: str, after: int = 0):
    return core.driver_state(_driver(token)["id"], after)


@app.post("/api/d/{token}/location")
async def location(token: str, loc: Loc):
    core.update_location(_driver(token)["id"], loc.lat, loc.lon)
    await _flush()
    return {"ok": True}


@app.post("/api/d/{token}/join")
async def join(token: str, loc: Loc):
    ok, msg = core.join_queue(_driver(token)["id"], loc.lat, loc.lon)
    await _flush()
    return {"ok": ok, "msg": msg}


@app.post("/api/d/{token}/leave")
async def leave(token: str):
    core.leave_queue(_driver(token)["id"], "Navbatdan chiqdingiz.")
    await _flush()
    return {"ok": True}


@app.post("/api/d/{token}/offer/{oid}/{act}")
async def offer_answer(token: str, oid: int, act: str):
    did = _driver(token)["id"]
    ok, msg = core.accept_offer(did, oid) if act == "accept" else core.decline_offer(did, oid)
    await _flush()
    return {"ok": ok, "msg": msg}


@app.post("/api/d/{token}/full/{ans}")
async def full(token: str, ans: str):
    msg = core.answer_full(_driver(token)["id"], ans == "yes")
    await _flush()
    return {"ok": True, "msg": msg}


@app.post("/api/d/{token}/warn/{action}")
async def warn(token: str, action: str):
    msg = core.answer_warn(_driver(token)["id"], action)
    await _flush()
    return {"ok": True, "msg": msg}


@app.post("/api/d/{token}/depart")
async def depart(token: str):
    core.depart(_driver(token)["id"])
    await _flush()
    return {"ok": True, "msg": "Oq yo'l!"}


@app.post("/api/d/{token}/noshow/{oid}")
async def noshow(token: str, oid: int):
    msg = core.noshow(_driver(token)["id"], oid)
    await _flush()
    return {"ok": True, "msg": msg}


@app.post("/api/d/{token}/seats")
async def seats(token: str, body: Delta):
    core.adjust_seats(_driver(token)["id"], body.delta)
    await _flush()
    return {"ok": True}


# ---------------------------------------------------------------- sinov rejimi (DEMO=1)
@app.post("/api/d/{token}/demo-order")
def demo_order(token: str):
    """Bitta telefon bilan sinash uchun: soxta mijoz buyurtmasi yaratadi."""
    if not config.DEMO:
        raise HTTPException(403, "DEMO rejimi o'chiq")
    d = _driver(token)
    r = core.qrow(d["id"])
    if not r:
        return {"ok": False, "msg": "Avval navbatga turing"}
    import random
    tg = -random.randint(1000, 9999)  # manfiy ID — Telegramga xabar ketmaydi
    db.run("INSERT OR IGNORE INTO customers(tg_id, name, phone) VALUES (?,?,?)",
           tg, "Sinov mijoz", f"+99890{random.randint(1000000, 9999999)}")
    zone = db.one("SELECT id FROM zones WHERE kind='village' ORDER BY RANDOM() LIMIT 1")["id"]
    ok, msg, oid = core.create_order(tg, r["direction"], zone, random.choice([1, 1, 2, 3]), random.choice([0, 0, 1]))
    core.outbox[:] = [x for x in core.outbox if x["to"] > 0]
    return {"ok": ok, "msg": msg}


@app.get("/demo")
def demo_driver():
    """DEMO rejimida botsiz sinash uchun: tayyor sinov haydovchisining ilovasini ochadi."""
    if not config.DEMO:
        raise HTTPException(403, "DEMO rejimi o'chiq")
    from fastapi.responses import RedirectResponse
    d = db.one("SELECT * FROM drivers WHERE tg_id=0")
    if not d:
        did = core.new_driver(0, "Sinov haydovchi", "+998900000000", "Oq Cobalt", "20 A 000 AA")
        db.run("UPDATE drivers SET status='active' WHERE id=?", did)
        d = core.driver(did)
    return RedirectResponse(f"/d/{d['token']}")


@app.get("/api/demo")
def demo_flag():
    return {"demo": config.DEMO}
