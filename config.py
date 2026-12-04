import os
import json
import base64
import pytz

WIB = pytz.timezone("Asia/Jakarta")
_DOT = chr(46)


def _env(nama: str, default: str = "") -> str:
    return os.environ.get(nama, default).strip()


def _int_env(nama: str, default: int) -> int:
    try:
        return int(_env(nama) or default)
    except ValueError:
        return default


# Mengambil & otomatis membersihkan spasi/Enter pada seluruh GitHub Secrets
TELEGRAM_BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = _env("TELEGRAM_CHAT_ID")
GEMINI_API_KEY = _env("GEMINI_API_KEY")
ZERNIO_API_KEY = _env("ZERNIO_API_KEY")
ZERNIO_TIKTOK_ID = _env("ZERNIO_TIKTOK_ID")
ZERNIO_IG_ID = _env("ZERNIO_IG_ID")
DRIVE_FOLDER_ID = _env("DRIVE_FOLDER_ID")
SHEET_ID = _env("SHEET_ID")
HF_SPACE_URL = _env("HF_SPACE_URL").rstrip("/")

_raw_sa = _env("GOOGLE_SERVICE_ACCOUNT_JSON")
GOOGLE_CREDS_DICT = {}
if _raw_sa:
    if _raw_sa.startswith("{"):
        GOOGLE_CREDS_DICT = json.loads(_raw_sa)
    else:
        GOOGLE_CREDS_DICT = json.loads(base64.b64decode(_raw_sa).decode("utf-8"))

# Pengaturan Produksi Harian
# FASE UJI COBA: default 1 video (6 klip = akun flow_01..flow_06).
# Saat 30 akun siap, isi Repository Variable GitHub "TOTAL_VIDEO_HARIAN" = 5
# (Settings > Secrets and variables > Actions > Variables). Tidak perlu ubah kode.
TOTAL_VIDEO_HARIAN = _int_env("TOTAL_VIDEO_HARIAN", 1)
KLIP_PER_VIDEO = 6
MAX_CONCURRENT_BROWSERS = 3
CIRCUIT_BREAKER_LIMIT = 3
DEBUG_DIR = "/tmp/debug"

# URL Target (anti-potong browser)
FLOW_URL = f"https://flow{_DOT}google{_DOT}com"
CLAUDE_URL = f"https://claude{_DOT}ai/new"
ZERNIO_BASE_URL = f"https://api{_DOT}zernio{_DOT}com/v1"
