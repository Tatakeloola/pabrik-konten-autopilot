import random
from datetime import datetime, timedelta
import requests
import config
import telegram_bot


def _potong(teks, n=300):
    return str(teks)[:n]


def jadwalkan_postingan_zernio(video_path: str, caption_lengkap: str, jam_target: int, menit_target: int = 0):
    """Mengunggah video ke Zernio dan menjadwalkan tayang bertahap ke TikTok & IG Reels"""
    if not config.ZERNIO_API_KEY:
        telegram_bot.kirim_pesan("ZERNIO_API_KEY belum diisi, upload dilewati.")
        return False

    headers = {"Authorization": f"Bearer {config.ZERNIO_API_KEY}"}

    # 1. Upload file media ke Zernio
    try:
        with open(video_path, "rb") as f:
            media_res = requests.post(
                f"{config.ZERNIO_BASE_URL}/media",
                headers=headers,
                files={"file": f},
                timeout=120
            )
        if media_res.status_code >= 400:
            raise RuntimeError(f"HTTP {media_res.status_code}: {_potong(media_res.text)}")
        info = media_res.json()
        media_url = info.get("url") or info.get("id")
        if not media_url:
            raise RuntimeError(f"Respons tanpa url/id media: {_potong(info)}")
    except Exception as e:
        telegram_bot.kirim_pesan(f"Gagal upload media ke Zernio: {_potong(e)}")
        return False

    # 2. Hitung waktu jadwal tayang WIB dengan variasi acak +- 7 menit
    sekarang = datetime.now(config.WIB)
    variasi_menit = random.randint(-7, 7)
    waktu_tayang = sekarang.replace(hour=jam_target % 24, minute=menit_target, second=0, microsecond=0)
    if jam_target >= 24 or waktu_tayang <= sekarang:
        waktu_tayang += timedelta(days=1)
    waktu_tayang += timedelta(minutes=variasi_menit)

    iso_schedule = waktu_tayang.isoformat()

    # 3. Buat jadwal posting ke TikTok dan Instagram Reels
    platforms = []
    if config.ZERNIO_TIKTOK_ID:
        platforms.append({"platform": "tiktok", "accountId": config.ZERNIO_TIKTOK_ID})
    if config.ZERNIO_IG_ID:
        platforms.append({"platform": "instagram", "accountId": config.ZERNIO_IG_ID})
    if not platforms:
        telegram_bot.kirim_pesan("ZERNIO_TIKTOK_ID dan ZERNIO_IG_ID kosong, tidak ada platform tujuan.")
        return False

    payload = {
        "content": caption_lengkap,
        "mediaUrls": [media_url],
        "platforms": platforms,
        "scheduledFor": iso_schedule,
        "timezone": "Asia/Jakarta"
    }

    try:
        post_res = requests.post(
            f"{config.ZERNIO_BASE_URL}/posts",
            headers={**headers, "Content-Type": "application/json"},
            json=payload,
            timeout=30
        )
        if post_res.status_code >= 400:
            raise RuntimeError(f"HTTP {post_res.status_code}: {_potong(post_res.text)}")
        return waktu_tayang.strftime("%H:%M WIB")
    except Exception as e:
        telegram_bot.kirim_pesan(f"Gagal menjadwalkan post di Zernio: {_potong(e)}")
        return False
