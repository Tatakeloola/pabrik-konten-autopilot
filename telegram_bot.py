import requests
import config

_DOT = chr(46)
BASE_URL = f"https://api{_DOT}telegram{_DOT}org/bot{config.TELEGRAM_BOT_TOKEN}"


def kirim_pesan(teks: str):
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        return
    url = f"{BASE_URL}/sendMessage"
    payload = {
        "chat_id": config.TELEGRAM_CHAT_ID,
        "text": teks,
        "parse_mode": "Markdown"
    }
    try:
        requests.post(url, json=payload, timeout=20)
    except Exception as e:
        print(f"Gagal kirim Telegram: {e}")


def kirim_video(video_path: str, caption: str = ""):
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        return
    url = f"{BASE_URL}/sendVideo"
    try:
        with open(video_path, "rb") as f:
            requests.post(
                url,
                data={"chat_id": config.TELEGRAM_CHAT_ID, "caption": caption, "parse_mode": "Markdown"},
                files={"video": f},
                timeout=120
            )
    except Exception as e:
        print(f"Gagal kirim video Telegram: {e}")


def cek_perintah_terbaru(last_update_id: int) -> tuple[list, int]:
    if not config.TELEGRAM_BOT_TOKEN:
        return [], last_update_id
    url = f"{BASE_URL}/getUpdates"
    params = {"offset": last_update_id + 1, "timeout": 5}
    perintah = []
    max_id = last_update_id

    try:
        resp = requests.get(url, params=params, timeout=15).json()
        for item in resp.get("result", []):
            uid = item.get("update_id", 0)
            if uid > max_id:
                max_id = uid
            msg = item.get("message", {})
            chat_id = str(msg.get("chat", {}).get("id", ""))
            text = msg.get("text", "").strip()
            if chat_id == str(config.TELEGRAM_CHAT_ID) and text.startswith("/"):
                perintah.append(text.lower())
    except Exception as e:
        print(f"Gagal baca update Telegram: {e}")

    return perintah, max_id
