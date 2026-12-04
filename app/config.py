"""Sozlamalar. Hammasi muhit o'zgaruvchilari (.env) orqali o'zgartiriladi."""
import os


def _env(name, default=None):
    v = os.getenv(name)
    return v if v not in (None, "") else default


BOT_TOKEN = _env("BOT_TOKEN")                      # @BotFather bergan token
BASE_URL = _env("BASE_URL", "http://localhost:8000").rstrip("/")  # server manzili (haydovchi ilovasi havolasi uchun)
ADMIN_IDS = {int(x) for x in _env("ADMIN_IDS", "").replace(" ", "").split(",") if x}
DB_PATH = _env("DB_PATH", "taksi.db")
DEMO = _env("DEMO", "0") == "1"                     # 1 bo'lsa: sinov uchun soxta buyurtma tugmasi ochiladi
TZ_OFFSET_HOURS = int(_env("TZ_OFFSET_HOURS", "5"))  # O'zbekiston vaqti UTC+5

PRICE = int(_env("PRICE", "15000"))                # oddiy narx
PRICE_DOOR = int(_env("PRICE_DOOR", "20000"))      # eshikdan eshikkacha (dan boshlab)

# Vaqtlar (soniya)
OFFER_TIMEOUT = int(_env("OFFER_TIMEOUT", "90"))   # haydovchi mijozga qo'ng'iroq qilib javob berish vaqti
FULL_TIMEOUT = int(_env("FULL_TIMEOUT", "120"))    # "To'ldingizmi?" savoliga javob vaqti
WARN_TIMEOUT = int(_env("WARN_TIMEOUT", "300"))    # hududdan chiqqandan keyin qaytish uchun vaqt
STALE_WARN = int(_env("STALE_WARN", "300"))        # lokatsiya kelmasa ogohlantirish
STALE_REMOVE = int(_env("STALE_REMOVE", "600"))    # lokatsiya kelmasa navbatdan chiqarish
ORDER_EXPIRE = int(_env("ORDER_EXPIRE", "2400"))   # taxi topilmagan buyurtma necha soniyadan keyin bekor bo'ladi
BOUNDARY_BUFFER = int(_env("BOUNDARY_BUFFER", "200"))  # GPS sakrashiga qarshi qo'shimcha masofa (metr)

NOSHOW_LIMIT = 3          # mijoz necha marta chiqmasa bloklanadi
NOSHOW_BLOCK_DAYS = 3

# Boshlang'ich hududlar. KOORDINATALAR TAXMINIY — bot ichida /zona buyrug'i bilan aniq joyga o'rnating.
DEFAULT_ZONES = [
    # (nom, tur, lat, lon, radius_metr)
    ("5-bo'lim", "village", 40.3500, 68.9500, 1500),
    ("6-bo'lim", "village", 40.3400, 68.9800, 1500),
    ("7-bo'lim", "village", 40.3300, 69.0100, 1500),
    ("8-bo'lim", "village", 40.3200, 69.0400, 1500),
    ("Guliston bekati", "city", 40.4897, 68.7842, 500),
]
