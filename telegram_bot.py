import os
import requests
import config

_DOT = chr(46)
BASE_URL = f"https://api{_DOT}telegram{_DOT}org/bot{config.TELEGRAM_BOT_TOKEN}"
BATAS_PANJANG = 4000          # batas Telegram 4096 karakter per pesan
BATAS_UKURAN_VIDEO = 49 * 1024 * 1024   # batas upload bot 50 MB


def _siap() -> bool:
    if not config.TELEGRAM_BOT_TOKEN:
        print("[TELEGRAM] TELEGRAM_BOT_TOKEN kosong -> pesan dilewati. Cek GitHub Secret.")
        return False
    if not config.TELEGRAM_CHAT_ID:
        print("[TELEGRAM] TELEGRAM_CHAT_ID kosong -> pesan dilewati. Cek GitHub Secret.")
        return False
    return True


def _cek_respons(aksi: str, resp) -> bool:
    """Mencatat hasil ke log Actions (tanpa token) dan mengembalikan True bila sukses."""
    try:
        data = resp.json()
    except Exception:
        data = {"raw": resp.text[:200]}
    if resp.status_code == 200 and isinstance(data, dict) and data.get("ok"):
        print(f"[TELEGRAM] {aksi}: OK")
        return True
    deskripsi = data.get("description", data) if isinstance(data, dict) else data
    print(f"[TELEGRAM] {aksi} GAGAL (HTTP {resp.status_code}): {deskripsi}")
    return False


def kirim_pesan(teks: str) -> bool:
    if not _siap():
        return False
    teks = str(teks)
    potongan = [teks[i:i + BATAS_PANJANG] for i in range(0, len(teks), BATAS_PANJANG)] or [""]
    semua_ok = True
    for bagian in potongan:
        try:
            resp = requests.post(
                f"{BASE_URL}/sendMessage",
                json={"chat_id": config.TELEGRAM_CHAT_ID, "text": bagian},
                timeout=20,
            )
            if not _cek_respons("sendMessage", resp):
                semua_ok = False
        except Exception as e:
            # Hanya nama error; pesan error requests bisa memuat URL berisi token.
            print(f"[TELEGRAM] sendMessage error: {type(e).__name__}")
            semua_ok = False
    return semua_ok


def kirim_video(video_path: str, caption: str = "") -> bool:
    if not _siap():
        return False
    caption = str(caption)[:1000]
    if not os.path.exists(video_path):
        kirim_pesan(f"{caption}\n\n(File video tidak ditemukan untuk dikirim.)")
        return False
    if os.path.getsize(video_path) > BATAS_UKURAN_VIDEO:
        kirim_pesan(f"{caption}\n\n(Video lebih dari 50 MB, tidak bisa dikirim lewat bot. Lihat di Google Drive: hasil_final.)")
        return False
    for metode, kolom in (("sendVideo", "video"), ("sendDocument", "document")):
        try:
            with open(video_path, "rb") as f:
                resp = requests.post(
                    f"{BASE_URL}/{metode}",
                    data={"chat_id": config.TELEGRAM_CHAT_ID, "caption": caption},
                    files={kolom: f},
                    timeout=180,
                )
            if _cek_respons(metode, resp):
                return True
        except Exception as e:
            print(f"[TELEGRAM] {metode} error: {type(e).__name__}")
    return False


def kirim_foto(foto_path: str, caption: str = "") -> bool:
    if not _siap() or not os.path.exists(foto_path):
        return False
    try:
        with open(foto_path, "rb") as f:
            resp = requests.post(
                f"{BASE_URL}/sendPhoto",
                data={"chat_id": config.TELEGRAM_CHAT_ID, "caption": str(caption)[:1000]},
                files={"photo": f},
                timeout=60,
            )
        return _cek_respons("sendPhoto", resp)
    except Exception as e:
        print(f"[TELEGRAM] sendPhoto error: {type(e).__name__}")
        return False


def cek_perintah_terbaru(last_update_id: int) -> tuple:
    """Mengembalikan (daftar_perintah_huruf_kecil, update_id_terbesar)."""
    if not config.TELEGRAM_BOT_TOKEN:
        return [], last_update_id
    perintah = []
    max_id = last_update_id
    try:
        resp = requests.get(
            f"{BASE_URL}/getUpdates",
            params={"offset": last_update_id + 1, "timeout": 5},
            timeout=20,
        )
        data = resp.json()
        if not data.get("ok"):
            print(f"[TELEGRAM] getUpdates GAGAL: {data.get('description', data)}")
            return [], last_update_id
        for item in data.get("result", []):
            uid = item.get("update_id", 0)
            if uid > max_id:
                max_id = uid
            msg = item.get("message", {}) or {}
            chat_id = str(msg.get("chat", {}).get("id", ""))
            text = (msg.get("text") or "").strip()
            if chat_id == str(config.TELEGRAM_CHAT_ID) and text.startswith("/"):
                kata = text.split()
                kata[0] = kata[0].split("@")[0]      # "/ulang@namabot" -> "/ulang"
                perintah.append(" ".join(kata).lower())
    except Exception as e:
        print(f"[TELEGRAM] getUpdates error: {type(e).__name__}")
    return perintah, max_id


def diagnosa() -> bool:
    """Tes menyeluruh jalur Telegram. Hasil dibaca di log GitHub Actions."""
    print("=== DIAGNOSA TELEGRAM ===")
    token = config.TELEGRAM_BOT_TOKEN
    chat = config.TELEGRAM_CHAT_ID
    print(f"TELEGRAM_BOT_TOKEN terisi : {bool(token)} (format token benar: {bool(token) and ':' in token})")
    print(f"TELEGRAM_CHAT_ID terisi   : {bool(chat)} (berupa angka: {bool(chat) and chat.lstrip('-').isdigit()})")
    if not token:
        print("-> Isi secret TELEGRAM_BOT_TOKEN (dari @BotFather).")
        return False

    try:
        me = requests.get(f"{BASE_URL}/getMe", timeout=15).json()
    except Exception as e:
        print(f"getMe error: {type(e).__name__}")
        return False
    if not me.get("ok"):
        print(f"getMe GAGAL: {me.get('description')} -> token salah/kedaluwarsa, buat ulang di @BotFather.")
        return False
    print(f"Bot ditemukan             : @{me['result'].get('username')}")

    try:
        upd = requests.get(f"{BASE_URL}/getUpdates", params={"timeout": 0}, timeout=15).json()
        if upd.get("ok"):
            ditemukan = {}
            for item in upd.get("result", []):
                ch = (item.get("message") or {}).get("chat") or {}
                if ch.get("id") is not None:
                    ditemukan[ch["id"]] = f"{ch.get('type')} / {ch.get('first_name') or ch.get('title') or '-'}"
            if ditemukan:
                print("Chat yang pernah mengirim pesan ke bot (chat id -> jenis / nama):")
                for cid, info in ditemukan.items():
                    print(f"   {cid} -> {info}")
                print("   (Jika repo Anda publik, hapus log run ini setelah selesai karena memuat chat id.)")
            else:
                print("Belum ada pesan masuk ke bot. Buka bot Anda di Telegram, tekan Start, kirim 'halo', lalu jalankan tes ini lagi.")
        else:
            print(f"getUpdates: {upd.get('description')}")
    except Exception as e:
        print(f"getUpdates error: {type(e).__name__}")

    if not chat:
        print("-> Isi secret TELEGRAM_CHAT_ID dengan salah satu chat id di atas.")
        return False

    try:
        resp = requests.post(
            f"{BASE_URL}/sendMessage",
            json={"chat_id": chat, "text": "Tes Telegram dari Pabrik Konten Autopilot: koneksi berhasil."},
            timeout=20,
        )
        data = resp.json()
    except Exception as e:
        print(f"sendMessage error: {type(e).__name__}")
        return False

    if data.get("ok"):
        print("sendMessage: OK -> cek Telegram Anda, pesan tes seharusnya sudah masuk.")
        return True

    deskripsi = str(data.get("description", ""))
    print(f"sendMessage GAGAL: {deskripsi}")
    if "chat not found" in deskripsi.lower():
        print("-> TELEGRAM_CHAT_ID salah, atau Anda belum menekan Start / mengirim pesan ke bot. "
              "Untuk grup, chat id diawali minus (-100...). Gunakan chat id dari daftar di atas.")
    elif "unauthorized" in deskripsi.lower():
        print("-> Token salah.")
    elif "blocked" in deskripsi.lower() or "forbidden" in deskripsi.lower():
        print("-> Bot diblokir atau belum boleh mengirim pesan. Buka bot, tekan Start / Unblock.")
    return False
