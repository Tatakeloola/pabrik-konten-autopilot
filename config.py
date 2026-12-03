import os
import json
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

GOOGLE_CREDS_DICT = json.loads(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "{}"))

# Pengaturan Produksi Harian
TOTAL_VIDEO_HARIAN = 5
KLIP_PER_VIDEO = 6
MAX_CONCURRENT_BROWSERS = 3  # Maksimal 3 Camoufox serentak agar RAM GitHub (7 GB) aman
CIRCUIT_BREAKER_LIMIT = 3    # Berhenti otomatis & lapor Telegram jika gagal 3x beruntun

# URL Target
FLOW_URL = "https://labs.google"
CLAUDE_URL = "https://claude.ai"
ZERNIO_BASE_URL = "https://zernio.com"
