import os
import json
import asyncio
import shutil
from datetime import datetime
from camoufox.async_api import AsyncCamoufox
from gradio_client import Client, handle_file
import config
import drive_sheets
import telegram_bot

def buat_srt_via_hf(video_path: str, srt_output_path: str) -> bool:
    """Mengirim klip MP4 ke Hugging Face Space faster-whisper untuk mendapatkan .srt"""
    try:
        client = Client(config.HF_SPACE_URL)
        result = client.predict(
            video_file=handle_file(video_path),
            api_name="/predict"
        )
        # result adalah tuple: (teks_srt, path_file_srt)
        srt_temp_path = result[1]
        if srt_temp_path and os.path.exists(srt_temp_path):
            shutil.copy(srt_temp_path, srt_output_path)
            return True
    except Exception as e:
        print(f"Error transkripsi HF Space: {e}")
    return False

async def jalankan_satu_klip_flow(akun_id: str, karakter_path: str, dialog_teks: str, out_mp4: str) -> bool:
    """Membuka 1 profil Camoufox untuk men-generate 1 klip 10 detik di Google Flow"""
    cookies_file = f"/tmp/{akun_id}.json"
    if not drive_sheets.download_file_by_name(f"{akun_id}.json", "cookies_backup", cookies_file):
        telegram_bot.kirim_pesan(f"⚠️ File cookies `{akun_id}.json` belum ada di folder `cookies_backup` Google Drive!")
        return False

    with open(cookies_file, "r", encoding="utf-8") as f:
        raw_cookies = json.load(f)

    # Normalisasi atribut sameSite agar kompatibel dengan Playwright/Camoufox
    clean_cookies = []
    for c in raw_cookies:
        cookie = {
            "name": c["name"],
            "value": c["value"],
            "domain": c["domain"],
            "path": c.get("path", "/"),
            "secure": c.get("secure", True),
            "httpOnly": c.get("httpOnly", False),
        }
        ss = str(c.get("sameSite", "")).capitalize()
        cookie["sameSite"] = ss if ss in ["Strict", "Lax", "None"] else "Lax"
        clean_cookies.append(cookie)

    try:
        async with AsyncCamoufox(headless=True) as browser:
            context = await browser.new_context(viewport={"width": 1280, "height": 800})
            await context.add_cookies(clean_cookies)
            page = await context.new_page()

            await page.goto(config.FLOW_URL, wait_until="networkidle", timeout=60000)
            await page.wait_for_timeout(4000)

            # Cek apakah sesi ter-logout (mengarah ke halaman Sign In Google)
            if "://google.com" in page.url:
                telegram_bot.kirim_pesan(f"🔐 *Sesi Login Habis:* Akun `{akun_id}` ter-logout. Silakan ekspor ulang cookies dari browser laptop dan unggah ke `cookies_backup/`.")
                return False

            # Klik New Project jika ada
            new_proj = page.locator("button:has-text('New project'), button:has-text('New Project')").first
            if await new_proj.is_visible():
                await new_proj.click()
                await page.wait_for_timeout(3000)

            # Unggah foto karakter utama
            file_input = page.locator("input[type='file']").first
            await file_input.set_input_files(karakter_path)
            await page.wait_for_timeout(4000)

            # Isi kotak prompt dengan dialog segmen 10 detik
            prompt_box = page.locator("textarea").first
            await prompt_box.fill(f"Talking head influencer speaking naturally to camera in Indonesian: \"{dialog_teks}\"")
            await page.wait_for_timeout(1500)

            # Klik Generate & Approve 30 kredit
            gen_btn = page.locator("button:has-text('Generate'), button[aria-label*='Generate']").first
            await gen_btn.click()
            await page.wait_for_timeout(3000)

            approve_btn = page.locator("button:has-text('Approve'), button:has-text('Confirm')").first
            if await approve_btn.is_visible():
                await approve_btn.click()

            # Tunggu proses render selesai & tombol Download muncul (maksimal 4 menit)
            download_btn = page.locator("button:has-text('Download'), a:has-text('Download')").first
            await download_btn.wait_for(state="visible", timeout=240000)

            async with page.expect_download() as download_info:
                await download_btn.click()
            download = await download_info.value
            await download.save_as(out_mp4)

            # Simpan cookies terbaru kembali ke Google Drive agar sesi tetap awet
            updated_cookies = await context.cookies()
            with open(cookies_file, "w", encoding="utf-8") as f:
                json.dump(updated_cookies, f)
            drive_sheets.upload_file(cookies_file, "cookies_backup", custom_name=f"{akun_id}.json")

            return os.path.exists(out_mp4)

    except Exception as e:
        print(f"Error pada {akun_id}: {e}")
        return False

async def jalankan_sesi_claude(akun_claude: str, sesi_ke: int, paket_dir: str, ref_video_path: str, out_final_mp4: str) -> dict:
    """Menjalankan Sesi 1, Sesi 2, atau Sesi 3 perakitan & motion graphic di Claude Web"""
    cookies_file = f"/tmp/{akun_claude}.json"
    if not drive_sheets.download_file_by_name(f"{akun_claude}.json", "cookies_backup", cookies_file):
        return {"status": "ERROR", "pesan": f"Cookies {akun_claude}.json tidak ditemukan"}

    with open(cookies_file, "r", encoding="utf-8") as f:
        raw_cookies = json.load(f)

    clean_cookies = []
    for c in raw_cookies:
        cookie = {
            "name": c["name"],
            "value": c["value"],
            "domain": c["domain"],
            "path": c.get("path", "/"),
            "secure": c.get("secure", True),
            "httpOnly": c.get("httpOnly", False),
        }
        ss = str(c.get("sameSite", "")).capitalize()
        cookie["sameSite"] = ss if ss in ["Strict", "Lax", "None"] else "Lax"
        clean_cookies.append(cookie)

    try:
        async with AsyncCamoufox(headless=True) as browser:
            context = await browser.new_context(viewport={"width": 1280, "height": 800})
            await context.add_cookies(clean_cookies)
            page = await context.new_page()

            if sesi_ke == 1:
                await page.goto(config.CLAUDE_URL, wait_until="networkidle", timeout=60000)
                await page.wait_for_timeout(4000)

                if "login" in page.url:
                    return {"status": "ERROR", "pesan": f"Akun {akun_claude} ter-logout"}

                # Kumpulkan seluruh file klip (.mp4), transkrip (.srt), dan video referensi
                semua_file = [ref_video_path]
                for i in range(1, 7):
                    semua_file.append(os.path.join(paket_dir, f"clip_{i}.mp4"))
                    semua_file.append(os.path.join(paket_dir, f"clip_{i}.srt"))

                file_input = page.locator("input[type='file']").first
                await file_input.set_input_files(semua_file)
                await page.wait_for_timeout(8000)

                master_prompt = (
                    "Gunakan Skill Motion Graphic. Rakit ke-6 klip video (clip_1.mp4 sampai clip_6.mp4) menjadi 1 video vertikal 9:16 berdurasi 60 detik. "
                    "Gunakan file transkrip .srt masing-masing klip sebagai patokan waktu akurat untuk memunculkan animasi teks dan motion graphic "
                    "yang meniru gaya visual, warna, dan transisi dari video referensi yang dilampirkan. Ekspor menjadi 1 file MP4 final."
                )
                chat_box = page.locator("div[contenteditable='true']").first
                await chat_box.fill(master_prompt)
                await page.keyboard.press("Enter")
            else:
                # Sesi 2 atau Sesi 3: Buka riwayat chat terakhir dan lanjutkan
                await page.goto("https://claude.ai", wait_until="networkidle", timeout=60000)
                await page.wait_for_timeout(4000)
                first_chat = page.locator("a[href*='/chat/']").first
                await first_chat.click()
                await page.wait_for_timeout(4000)

                chat_box = page.locator("div[contenteditable='true']").first
                await chat_box.fill("lanjutkan projek ini dari titik kamu berhenti")
                await page.keyboard.press("Enter")

            # Pantau hasil hingga tombol Download muncul ATAU terkena limit 5 jam (maksimal pantau 12 menit)
            for _ in range(72):
                await page.wait_for_timeout(10000)
                dl_btn = page.locator("button:has-text('Download'), a:has-text('Download')").last
                if await dl_btn.is_visible():
                    async with page.expect_download() as dl_info:
                        await dl_btn.click()
                    dl = await dl_info.value
                    await dl.save_as(out_final_mp4)

                    # Simpan cookies & URL chat
                    updated_cookies = await context.cookies()
                    with open(cookies_file, "w", encoding="utf-8") as f:
                        json.dump(updated_cookies, f)
                    drive_sheets.upload_file(cookies_file, "cookies_backup", custom_name=f"{akun_claude}.json")

                    return {"status": "SELESAI", "chat_url": page.url}

                limit_banner = page.locator("text=/limit|usage limit|5 hours/i").first
                if await limit_banner.is_visible():
                    waktu_stop = datetime.now(config.WIB).isoformat()
                    return {"status": "LIMIT", "stop_time": waktu_stop, "chat_url": page.url}

            waktu_stop = datetime.now(config.WIB).isoformat()
            return {"status": "LIMIT", "stop_time": waktu_stop, "chat_url": page.url}

    except Exception as e:
        return {"status": "ERROR", "pesan": str(e)}
