import os
import json
import base64
import pytz

WIB = pytz.timezone("Asia/Jakarta")

# Mengambil seluruh kunci rahasia dari GitHub Secrets
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
ZERNIO_API_KEY = os.environ.get("ZERNIO_API_KEY", "")
ZERNIO_TIKTOK_ID = os.environ.get("ZERNIO_TIKTOK_ID", "")
ZERNIO_IG_ID = os.environ.get("ZERNIO_IG_ID", "")
DRIVE_FOLDER_ID = os.environ.get("DRIVE_FOLDER_ID", "")
SHEET_ID = os.environ.get("SHEET_ID", "")
HF_SPACE_URL = os.environ.get("HF_SPACE_URL", "").rstrip("/")

_raw_sa = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
GOOGLE_CREDS_DICT = {}
if _raw_sa:
    if _raw_sa.startswith("{"):
        GOOGLE_CREDS_DICT = json.loads(_raw_sa)
    else:
        try:
            decoded = base64.b64decode(_raw_sa).decode("utf-8")
            GOOGLE_CREDS_DICT = json.loads(decoded)
        except Exception as e:
            raise ValueError(f"Format GOOGLE_SERVICE_ACCOUNT_JSON tidak valid! Pastikan Anda menyalin isi utuh file .json yang diawali tanda kurung kurawal {{ dan diakhiri }}. Detail: {e}")

# Pengaturan Produksi Harian
TOTAL_VIDEO_HARIAN = 5
KLIP_PER_VIDEO = 6
MAX_CONCURRENT_BROWSERS = 3
CIRCUIT_BREAKER_LIMIT = 3

# URL Target
FLOW_URL = "https://google.com"
CLAUDE_URL = "https://claude.ai"
ZERNIO_BASE_URL = "https://zernio.com"
