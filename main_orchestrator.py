import os
import sys
import json
import asyncio
from datetime import datetime, timedelta
import config
import drive_sheets
import gemini_brain
import camoufox_worker
import telegram_bot
import zernio_uploader


def tahap_1_naskah():
    tgl_hari_ini = datetime.now(config.WIB).strftime("%Y-%m-%d")
    ide_list = drive_sheets.ambil_ide_harian(config.TOTAL_VIDEO_HARIAN)

    if not ide_list:
        telegram_bot.kirim_pesan("Bank Ide Kosong! Tidak ada baris berstatus BELUM di Google Sheets.")
        return

    state = {
        "tanggal": tgl_hari_ini,
        "last_telegram_update_id": 0,
        "video": {}
    }

    ringkasan_pagi = [f"Produksi Dini Hari Dimulai ({tgl_hari_ini})\nGemini menyiapkan {len(ide_list)} naskah:\n"]

    for idx, item in enumerate(ide_list, start=1):
        vid_key = f"video_{idx}"
        hasil_ai = gemini_brain.buat_naskah_dan_metadata(item["ide"])
        drive_sheets.update_status_ide(item["row_num"], "DIPROSES", tgl_hari_ini)

        state["video"][vid_key] = {
            "row_num": item["row_num"],
            "ide_awal": item["ide"],
            "naskah": hasil_ai,
            "outfit_file": None,
            "klip_selesai": [],
            "status_claude": "MENUNGGU",
            "stop_time": None,
            "batal_upload": False,
            "sudah_dijadwalkan": False
        }
        ringkasan_pagi.append(f"{idx}. {hasil_ai['judul']}")

    drive_sheets.simpan_state(state)
    telegram_bot.kirim_pesan("\n".join(ringkasan_pagi))


async def tahap_2_produksi_klip():
    state = drive_sheets.baca_state()
    if not state.get("video"):
        return

    karakter_path = "/tmp/karakter_master.png"
    if not drive_sheets.download_file_by_name("karakter_master.png", "aset_tetap", karakter_path):
        telegram_bot.kirim_pesan("Error Kritis: File karakter_master.png tidak ditemukan di folder aset_tetap!")
        return

    outfit_paths = {}
    outfit_terpakai = []
    for vid_idx in range(1, config.TOTAL_VIDEO_HARIAN + 1):
        vid_key = f"video_{vid_idx}"
        if vid_key not in state["video"]:
            continue
        local_outfit = f"/tmp/outfit_{vid_idx}.png"
        nama_outfit = drive_sheets.pilih_outfit_acak(local_outfit, sudah_dipakai=outfit_terpakai)
        if nama_outfit:
            outfit_terpakai.append(nama_outfit)
            outfit_paths[vid_key] = local_outfit
            state["video"][vid_key]["outfit_file"] = nama_outfit
        else:
            outfit_paths[vid_key] = None

    semaphore = asyncio.Semaphore(config.MAX_CONCURRENT_BROWSERS)
    gagal_beruntun = 0
    circuit_tripped = False

    async def proses_klip(vid_idx: int, seg_idx: int, dialog: str):
        nonlocal gagal_beruntun, circuit_tripped
        if circuit_tripped:
            return

        async with semaphore:
            if circuit_tripped:
                return
            akun_num = (vid_idx - 1) * 6 + seg_idx
            akun_id = f"flow_{akun_num:02d}"
            vid_key = f"video_{vid_idx}"
            work_dir = f"/tmp/{vid_key}"
            os.makedirs(work_dir, exist_ok=True)

            mp4_path = os.path.join(work_dir, f"clip_{seg_idx}.mp4")
            srt_path = os.path.join(work_dir, f"clip_{seg_idx}.srt")
            outfit_file = outfit_paths.get(vid_key)

            sukses_video = await camoufox_worker.jalankan_satu_klip_flow(
                akun_id, karakter_path, outfit_file, dialog, mp4_path
            )
            if not sukses_video:
                gagal_beruntun += 1
                if gagal_beruntun >= config.CIRCUIT_BREAKER_LIMIT:
                    circuit_tripped = True
                    telegram_bot.kirim_pesan(
                        f"CIRCUIT BREAKER AKTIF! Terjadi {gagal_beruntun} kegagalan beruntun di Google Flow (terakhir pada {akun_id}). Proses dihentikan otomatis."
                    )
                return

            gagal_beruntun = 0
            if not camoufox_worker.buat_srt_via_hf(mp4_path, srt_path):
                with open(srt_path, "w", encoding="utf-8") as f:
                    f.write(f"1\n00:00:00,000 --> 00:00:10,000\n{dialog}\n")

            rev_id = drive_sheets.get_subfolder_id(drive_sheets.get_services()[0], "review_klip")
            drive_sheets.upload_file(mp4_path, vid_key, parent_id=rev_id)
            drive_sheets.upload_file(srt_path, vid_key, parent_id=rev_id)

            if seg_idx not in state["video"][vid_key]["klip_selesai"]:
                state["video"][vid_key]["klip_selesai"].append(seg_idx)

    tasks = []
    for vid_idx in range(1, config.TOTAL_VIDEO_HARIAN + 1):
        vid_key = f"video_{vid_idx}"
        if vid_key not in state["video"]:
            continue
        segmen_list = state["video"][vid_key]["naskah"]["segmen"]
        for seg in segmen_list:
            tasks.append(proses_klip(vid_idx, seg["nomor"], seg["dialog"]))

    await asyncio.gather(*tasks)
    drive_sheets.simpan_state(state)


def tahap_3_laporan_pagi():
    state = drive_sheets.baca_state()
    if not state.get("video"):
        return

    for vid_key, data in state["video"].items():
        vid_num = vid_key.split("_")[1]
        klip_ok = sorted(data.get("klip_selesai", []))
        judul = data["naskah"]["judul"]
        outfit_info = data.get("outfit_file") or "Bawaan karakter_master"
        pesan = (
            f"EVALUASI KLIP - VIDEO {vid_num}\n"
            f"Judul: {judul}\n"
            f"Outfit: {outfit_info}\n"
            f"Klip Siap: {len(klip_ok)}/6 ({klip_ok})\n"
            f"Cek di Google Drive: Proyek_Influencer/review_klip/{vid_key}\n"
            f"Jeda koreksi hingga 08.00 WIB. Balas /ulang {vid_num} <nomor_klip> jika ada klip yang ingin diulang."
        )
        telegram_bot.kirim_pesan(pesan)


async def tahap_3b_cek_koreksi_telegram():
    state = drive_sheets.baca_state()
    if not state:
        return

    last_id = state.get("last_telegram_update_id", 0)
    perintah_list, new_last_id = telegram_bot.cek_perintah_terbaru(last_id)
    state["last_telegram_update_id"] = new_last_id

    for cmd in perintah_list:
        parts = cmd.split()
        if cmd.startswith("/batal") and len(parts) >= 2:
            vid_num = parts[1].replace("video", "")
            vid_key = f"video_{vid_num}"
            if vid_key in state["video"]:
                state["video"][vid_key]["batal_upload"] = True
                telegram_bot.kirim_pesan(f"Video {vid_num} ditandai BATAL UPLOAD sesuai perintah Anda.")

        elif cmd.startswith("/ulang") and len(parts) >= 3:
            vid_num = int(parts[1].replace("video", ""))
            seg_num = int(parts[2].replace("klip", ""))
            vid_key = f"video_{vid_num}"
            if vid_key in state["video"]:
                telegram_bot.kirim_pesan(f"Merender ulang Video {vid_num} Klip {seg_num}...")
                karakter_path = "/tmp/karakter_master.png"
                drive_sheets.download_file_by_name("karakter_master.png", "aset_tetap", karakter_path)

                outfit_path = None
                nama_outfit = state["video"][vid_key].get("outfit_file")
                if nama_outfit:
                    outfit_path = f"/tmp/outfit_ulang_{vid_num}.png"
                    aset_id = drive_sheets.get_subfolder_id(drive_sheets.get_services()[0], "aset_tetap")
                    drive_sheets.download_file_by_name(nama_outfit, "koleksi_outfit", outfit_path, parent_id=aset_id)

                dialog = state["video"][vid_key]["naskah"]["segmen"][seg_num - 1]["dialog"]
                akun_id = f"flow_{(vid_num - 1) * 6 + seg_num:02d}"
                mp4_out = f"/tmp/ulang_{vid_num}_{seg_num}.mp4"
                srt_out = f"/tmp/ulang_{vid_num}_{seg_num}.srt"
                if await camoufox_worker.jalankan_satu_klip_flow(akun_id, karakter_path, outfit_path, dialog, mp4_out):
                    camoufox_worker.buat_srt_via_hf(mp4_out, srt_out)
                    rev_id = drive_sheets.get_subfolder_id(drive_sheets.get_services()[0], "review_klip")
                    drive_sheets.upload_file(mp4_out, vid_key, parent_id=rev_id, custom_name=f"clip_{seg_num}.mp4")
                    drive_sheets.upload_file(srt_out, vid_key, parent_id=rev_id, custom_name=f"clip_{seg_num}.srt")
                    telegram_bot.kirim_pesan(f"Video {vid_num} Klip {seg_num} berhasil diperbarui!")

    drive_sheets.simpan_state(state)


async def tahap_4_claude_dinamis(mode_sesi: int):
    state = drive_sheets.baca_state()
    if not state.get("video"):
        return

    sekarang = datetime.now(config.WIB)
    semaphore = asyncio.Semaphore(config.MAX_CONCURRENT_BROWSERS)

    async def proses_satu_claude(vid_idx: int):
        vid_key = f"video_{vid_idx}"
        data = state["video"].get(vid_key)
        if not data:
            return

        status_skrg = data.get("status_claude", "MENUNGGU")
        if mode_sesi == 1 and status_skrg != "MENUNGGU":
            return
        if mode_sesi == 2 and status_skrg != "LIMIT_SESI_1":
            return
        if mode_sesi == 3 and status_skrg != "LIMIT_SESI_2":
            return

        if mode_sesi in [2, 3] and data.get("stop_time"):
            waktu_stop = datetime.fromisoformat(data["stop_time"])
            if sekarang < waktu_stop + timedelta(hours=5, minutes=5):
                return

        async with semaphore:
            akun_claude = f"claude_{vid_idx:02d}"
            paket_dir = f"/tmp/claude_work_{vid_idx}"
            os.makedirs(paket_dir, exist_ok=True)

            ref_path = None
            if mode_sesi == 1:
                rev_parent = drive_sheets.get_subfolder_id(drive_sheets.get_services()[0], "review_klip")
                for i in range(1, 7):
                    drive_sheets.download_file_by_name(
                        f"clip_{i}.mp4", vid_key, os.path.join(paket_dir, f"clip_{i}.mp4"), parent_id=rev_parent
                    )
                    drive_sheets.download_file_by_name(
                        f"clip_{i}.srt", vid_key, os.path.join(paket_dir, f"clip_{i}.srt"), parent_id=rev_parent
                    )
                ref_path = drive_sheets.pilih_referensi_acak(paket_dir)

            out_final = os.path.join(paket_dir, f"final_video_{vid_idx}.mp4")
            hasil = await camoufox_worker.jalankan_sesi_claude(akun_claude, mode_sesi, paket_dir, ref_path, out_final)

            if hasil["status"] == "SELESAI":
                drive_sheets.upload_file(out_final, "hasil_final", custom_name=f"{state['tanggal']}_video_{vid_idx}.mp4")
                data["status_claude"] = f"BERES_SESI_{mode_sesi}"
                drive_sheets.update_status_ide(data["row_num"], "SELESAI", state["tanggal"])
                caption_preview = (
                    f"Pratinjau Video {vid_idx} (Selesai Sesi {mode_sesi})\n"
                    f"Judul: {data['naskah']['judul']}\n"
                    f"Balas /batal {vid_idx} jika tidak ingin di-upload."
                )
                telegram_bot.kirim_video(out_final, caption_preview)

            elif hasil["status"] == "LIMIT":
                data["status_claude"] = f"LIMIT_SESI_{mode_sesi}"
                data["stop_time"] = hasil["stop_time"]
                telegram_bot.kirim_pesan(
                    f"Video {vid_idx} ({akun_claude}) terkena limit Sesi {mode_sesi} pada {hasil['stop_time'][11:16]} WIB. Otomatis lanjut +5 jam 5 menit."
                )

            else:
                telegram_bot.kirim_pesan(f"Error Claude ({akun_claude}): {hasil.get('pesan')}")

    tasks = [proses_satu_claude(i) for i in range(1, config.TOTAL_VIDEO_HARIAN + 1)]
    await asyncio.gather(*tasks)
    drive_sheets.simpan_state(state)


def tahap_5_upload_zernio(gelombang: int):
    state = drive_sheets.baca_state()
    if not state.get("video"):
        return

    slot_gelombang_1 = [16, 18, 20, 22, 23]
    idx_slot = 0
    laporan = [f"Jadwal Upload Zernio (Gelombang {gelombang})"]

    for vid_idx in range(1, config.TOTAL_VIDEO_HARIAN + 1):
        vid_key = f"video_{vid_idx}"
        data = state["video"].get(vid_key)
        if not data or data.get("batal_upload") or data.get("sudah_dijadwalkan"):
            continue

        status_c = data.get("status_claude", "")
        cocok_gel_1 = (gelombang == 1 and status_c in ["BERES_SESI_1", "BERES_SESI_2"])
        cocok_gel_2 = (gelombang == 2 and status_c == "BERES_SESI_3")

        if cocok_gel_1 or cocok_gel_2:
            nama_file = f"{state['tanggal']}_video_{vid_idx}.mp4"
            local_mp4 = f"/tmp/{nama_file}"
            if drive_sheets.download_file_by_name(nama_file, "hasil_final", local_mp4):
                jam_target = slot_gelombang_1[idx_slot] if gelombang == 1 else 24
                menit_target = 0 if gelombang == 1 else (idx_slot * 20)
                idx_slot += 1

                tags = " ".join(data["naskah"].get("hashtags", []))
                caption_full = f"{data['naskah']['caption_sosmed']}\n\n{tags}"

                jam_terjadwal = zernio_uploader.jadwalkan_postingan_zernio(
                    local_mp4, caption_full, jam_target, menit_target
                )
                if jam_terjadwal:
                    data["sudah_dijadwalkan"] = True
                    laporan.append(f"Video {vid_idx} ({data['naskah']['judul']}) -> Tayang {jam_terjadwal}")

    drive_sheets.simpan_state(state)
    if len(laporan) > 1:
        telegram_bot.kirim_pesan("\n".join(laporan))


if __name__ == "__main__":
    aksi = sys.argv[1] if len(sys.argv) > 1 else ""
    if aksi == "naskah":
        tahap_1_naskah()
    elif aksi == "flow":
        asyncio.run(tahap_2_produksi_klip())
    elif aksi == "laporan_pagi":
        tahap_3_laporan_pagi()
    elif aksi == "cek_telegram":
        asyncio.run(tahap_3b_cek_koreksi_telegram())
    elif aksi == "claude_1":
        asyncio.run(tahap_4_claude_dinamis(1))
    elif aksi == "claude_2":
        asyncio.run(tahap_4_claude_dinamis(2))
    elif aksi == "claude_3":
        asyncio.run(tahap_4_claude_dinamis(3))
    elif aksi == "upload_1":
        tahap_5_upload_zernio(1)
    elif aksi == "upload_2":
        tahap_5_upload_zernio(2)
