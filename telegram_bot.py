import requests
import config

BASE_URL = f"https://telegram.org{config.TELEGRAM_BOT_TOKEN}"

def kirim_pesan(teks: str):
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        return
    try:
        requests.post(
            f"{BASE_URL}/sendMessage",
            json={
                "chat_id": config.TELEGRAM_CHAT_ID,
                "text": teks,
                "parse_mode": "Markdown",
                "disable_web_page_preview": True
            },
            timeout=15
        )
    except Exception as e:
        print(f"Gagal kirim Telegram: {e}")

def kirim_video(video_path: str, caption: str):
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        return
    try:
        with open(video_path, "rb") as vf:
            requests.post(
                f"{BASE_URL}/sendVideo",
                data={"chat_id": config.TELEGRAM_CHAT_ID, "caption": caption[:1000]},
                files={"video": vf},
                timeout=60
            )
    except Exception as e:
        print(f"Gagal kirim video Telegram: {e}")

def cek_perintah_terbaru(last_update_id: int = 0):
    """Membaca balasan perintah /ulang atau /batal dari chat Anda"""
    if not config.TELEGRAM_BOT_TOKEN:
        return [], last_update_id
    try:
        res = requests.get(
            f"{BASE_URL}/getUpdates",
            params={"offset": last_update_id + 1, "timeout": 5},
            timeout=15
        ).json()
        perintah = []
        max_id = last_update_id
        for item in res.get("result", []):
            uid = item.get("update_id", 0)
            if uid > max_id:
                max_id = uid
            msg = item.get("message", {})
            if str(msg.get("chat", {}).get("id")) == str(config.TELEGRAM_CHAT_ID):
                text = msg.get("text", "").strip().lower()
                if text.startswith("/ulang") or text.startswith("/batal"):
                    perintah.append(text)
        return perintah, max_id
    except Exception as e:
        print(f"Gagal baca update Telegram: {e}")
        return [], last_update_id
