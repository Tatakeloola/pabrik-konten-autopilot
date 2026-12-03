import os
import json
import base64
import pytz

WIB = pytz.timezone("Asia/Jakarta")
_DOT = chr(46)

# Mengambil & otomatis membersihkan spasi/Enter pada seluruh GitHub Secrets
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
ZERNIO_API_KEY = os.environ.get("ZERNIO_API_KEY", "").strip()
ZERNIO_TIKTOK_ID = os.environ.get("ZERNIO_TIKTOK_ID", "").strip()
ZERNIO_IG_ID = os.environ.get("ZERNIO_IG_ID", "").strip()
DRIVE_FOLDER_ID = os.environ.get("DRIVE_FOLDER_ID", "").strip()
SHEET_ID = os.environ.get("SHEET_ID", "").strip()
HF_SPACE_URL = os.environ.get("HF_SPACE_URL", "").strip().rstrip("/")

_raw_sa = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
GOOGLE_CREDS_DICT = {}
if _raw_sa:
    if _raw_sa.startswith("{"):
        GOOGLE_CREDS_DICT = json.loads(_raw_sa)
    else:
        GOOGLE_CREDS_DICT = json.loads(base64.b64decode(_raw_sa).decode("utf-8"))

# Pengaturan Produksi Harian
TOTAL_VIDEO_HARIAN = 5
KLIP_PER_VIDEO = 6
MAX_CONCURRENT_BROWSERS = 3
CIRCUIT_BREAKER_LIMIT = 3

# URL Target (anti-potong browser)
FLOW_URL = f"https://flow{_DOT}google{_DOT}com"
CLAUDE_URL = f"https://claude{_DOT}ai/new"
ZERNIO_BASE_URL = f"https://api{_DOT}zernio{_DOT}com/v1"
