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

_JUMLAH_LAPORAN_ERROR = 0
_MAKS_LAPORAN_ERROR = 3   # batasi notifikasi error per run agar Telegram tidak banjir


def buat_srt_via_hf(video_path: str, srt_output_path: str) -> bool:
    try:
        client = Client(config.HF_SPACE_URL)
        result = client.predict(
            video_file=handle_file(video_path),
            api_name="/predict"
        )
        kandidat = list(result) if isinstance(result, (list, tuple)) else [result]
        for item in kandidat:
            if isinstance(item, str) and item.lower().endswith(".srt") and os.path.exists(item):
                shutil.copy(item, srt_output_path)
                return True
        print(f"Transkripsi HF Space tidak mengembalikan file .srt. Isi hasil: {str(result)[:200]}")
    except Exception as e:
        print(f"Error transkripsi HF Space: {e}")
    return False


def _lapor_error(teks: str):
    global _JUMLAH_LAPORAN_ERROR
    print(teks)
    if _JUMLAH_LAPORAN_ERROR < _MAKS_LAPORAN_ERROR:
        _JUMLAH_LAPORAN_ERROR += 1
        telegram_bot.kirim_pesan(teks)


async def _simpan_debug(page, akun_id: str, alasan: str):
    """Screenshot + daftar tombol terlihat, untuk memperbaiki selector Flow yang meleset."""
    try:
        os.makedirs(config.DEBUG_DIR, exist_ok=True)
        path_png = os.path.join(config.DEBUG_DIR, f"{akun_id}_{alasan}.png")
        await page.screenshot(path=path_png, full_page=True)
        print(f"[DEBUG {akun_id}] URL saat gagal: {page.url}")
        try:
            tombol = await page.locator("button").all_inner_texts()
            tombol = [t.strip().replace("\n", " ")[:40] for t in tombol if t.strip()][:40]
            print(f"[DEBUG {akun_id}] Tombol terlihat: {tombol}")
        except Exception:
            pass
        try:
            drive_sheets.upload_file(path_png, "debug_log")
        except Exception as e:
            print(f"[DEBUG {akun_id}] Gagal upload screenshot ke Drive: {type(e).__name__}")
        return path_png
    except Exception as e:
        print(f"[DEBUG {akun_id}] Gagal membuat screenshot: {type(e).__name__}")
        return None


async def _alur_flow(page, context, cookies_file, akun_id, karakter_path, outfit_path, dialog_teks, out_mp4) -> bool:
    await page.goto(config.FLOW_URL, wait_until="networkidle", timeout=60000)
    await page.wait_for_timeout(4000)

    # Halaman login Google beralamat accounts.google.com
    if ("accounts" + config._DOT + "google") in page.url:
        telegram_bot.kirim_pesan(f"Sesi Login Habis: Akun {akun_id} ter-logout. Ekspor ulang cookies dari Firefox.")
        await _simpan_debug(page, akun_id, "logout")
        return False

    new_proj = page.locator("button:has-text('New project'), button:has-text('New Project')").first
    if await new_proj.is_visible():
        await new_proj.click()
        await page.wait_for_timeout(3000)

    agent_toggle = page.locator("button[aria-label*='Agent'], button:has-text('Agent')").first
    if await agent_toggle.is_visible():
        aria_pressed = await agent_toggle.get_attribute("aria-pressed")
        if aria_pressed == "false":
            await agent_toggle.click()
            await page.wait_for_timeout(1000)

    settings_btn = page.locator("button[aria-label*='Settings'], button:has-text('Omni'), button:has-text('Veo')").first
    if await settings_btn.is_visible():
        await settings_btn.click()
        await page.wait_for_timeout(1500)
        omni_opt = page.locator("text=/Omni 1.2 Flash/i").first
        if await omni_opt.is_visible():
            await omni_opt.click()
        ratio_opt = page.locator("text=/9:16/").first
        if await ratio_opt.is_visible():
            await ratio_opt.click()
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(1000)

    file_input = page.locator("input[type='file']").first
    if outfit_path and os.path.exists(outfit_path):
        await file_input.set_input_files([karakter_path, outfit_path])
        prompt_text = (
            f"Use Omni 1.2 Flash, vertical 9:16 aspect ratio, 1x output. "
            f"Character reference: the exact person from the first uploaded image (karakter_master.png) wearing the exact outfit from the second uploaded image. "
            f"Voice: keep a consistent natural Indonesian male/female influencer voice tone across all clips. "
            f"Action: Talking head influencer looking directly at the camera with natural hand gestures, speaking clearly in Indonesian: \"{dialog_teks}\""
        )
    else:
        await file_input.set_input_files(karakter_path)
        prompt_text = (
            f"Use Omni 1.2 Flash, vertical 9:16 aspect ratio, 1x output. "
            f"Character reference: the exact person from the uploaded image (karakter_master.png). "
            f"Voice: keep a consistent natural Indonesian influencer voice tone across all clips. "
            f"Action: Talking head influencer looking directly at the camera with natural hand gestures, speaking clearly in Indonesian: \"{dialog_teks}\""
        )

    await page.wait_for_timeout(5000)

    prompt_box = page.locator("textarea").first
    await prompt_box.fill(prompt_text)
    await page.wait_for_timeout(1500)

    gen_btn = page.locator("button:has-text('Generate'), button[aria-label*='Generate']").first
    await gen_btn.click()
    await page.wait_for_timeout(3000)

    approve_btn = page.locator("button:has-text('Approve'), button:has-text('Confirm')").first
    if await approve_btn.is_visible():
        await approve_btn.click()

    download_btn = page.locator("button:has-text('Download'), a:has-text('Download')").first
    await download_btn.wait_for(state="visible", timeout=240000)

    async with page.expect_download() as download_info:
        await download_btn.click()
    download = await download_info.value
    await download.save_as(out_mp4)

    updated_cookies = await context.cookies()
    with open(cookies_file, "w", encoding="utf-8") as f:
        json.dump(updated_cookies, f)
    drive_sheets.upload_file(cookies_file, "cookies_backup", custom_name=f"{akun_id}.json")

    return os.path.exists(out_mp4)


async def jalankan_satu_klip_flow(akun_id: str, karakter_path: str, outfit_path: str, dialog_teks: str, out_mp4: str) -> bool:
    cookies_file = f"/tmp/{akun_id}.json"
    if not drive_sheets.download_file_by_name(f"{akun_id}.json", "cookies_backup", cookies_file):
        _lapor_error(f"File cookies {akun_id}.json belum ada di folder cookies_backup Google Drive!")
        return False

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
            try:
                return await _alur_flow(
                    page, context, cookies_file, akun_id, karakter_path, outfit_path, dialog_teks, out_mp4
                )
            except Exception as e:
                path_png = await _simpan_debug(page, akun_id, "error")
                _lapor_error(f"Flow gagal di {akun_id}: {type(e).__name__}: {str(e)[:250]}")
                if path_png and _JUMLAH_LAPORAN_ERROR <= 1:
                    telegram_bot.kirim_foto(path_png, f"Tampilan terakhir Flow saat {akun_id} gagal")
                return False
    except Exception as e:
        _lapor_error(f"Browser Flow gagal dijalankan untuk {akun_id}: {type(e).__name__}: {str(e)[:250]}")
        return False


async def jalankan_sesi_claude(akun_claude: str, sesi_ke: int, paket_dir: str, ref_video_path: str, out_final_mp4: str) -> dict:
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

                semua_file = []
                if ref_video_path and os.path.exists(ref_video_path):
                    semua_file.append(ref_video_path)
                for i in range(1, 7):
                    semua_file.append(os.path.join(paket_dir, f"clip_{i}.mp4"))
                    semua_file.append(os.path.join(paket_dir, f"clip_{i}.srt"))

                file_input = page.locator("input[type='file']").first
                await file_input.set_input_files(semua_file)
                await page.wait_for_timeout(8000)

                nama_ref = os.path.basename(ref_video_path) if ref_video_path else "video referensi"
                master_prompt = (
                    f"Use the Motion Graphic skill. Create a full 60-second vertical 9:16 talking head video by combining "
                    f"clip_1.mp4, clip_2.mp4, clip_3.mp4, clip_4.mp4, clip_5.mp4, and clip_6.mp4 in exact sequential order. "
                    f"Use {nama_ref} strictly as the visual style, typography, color palette, and motion graphic transition reference. "
                    f"Synchronize every animated text callout, icon, and data visualization precisely with the timestamps in clip_1.srt through clip_6.srt. "
                    f"Alternate smoothly between the talking head speaker and full-screen motion graphic overlays, then render and export the final merged MP4 file."
                )
                chat_box = page.locator("div[contenteditable='true']").first
                await chat_box.fill(master_prompt)
                await page.keyboard.press("Enter")
            else:
                await page.goto("https://claude.ai", wait_until="networkidle", timeout=60000)
                await page.wait_for_timeout(4000)
                first_chat = page.locator("a[href*='/chat/']").first
                await first_chat.click()
                await page.wait_for_timeout(4000)

                chat_box = page.locator("div[contenteditable='true']").first
                await chat_box.fill("continue from last point")
                await page.keyboard.press("Enter")

            for _ in range(72):
                await page.wait_for_timeout(10000)
                dl_btn = page.locator("button:has-text('Download'), a:has-text('Download')").last
                if await dl_btn.is_visible():
                    async with page.expect_download() as dl_info:
                        await dl_btn.click()
                    dl = await dl_info.value
                    await dl.save_as(out_final_mp4)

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
