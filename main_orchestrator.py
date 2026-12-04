import os
import sys
import asyncio
import subprocess
from datetime import datetime, timedelta
import config
import drive_sheets
import gemini_brain
import camoufox_worker
import telegram_bot
import zernio_uploader


# ---------------------------------------------------------------------------
# Utilitas
# ---------------------------------------------------------------------------

def _urut_kunci_video(state: dict) -> list:
    """['video_1', 'video_2', ...] terurut numerik, sesuai isi state (bukan sekadar angka konfigurasi)."""
    return sorted(state.get("video", {}).keys(), key=lambda k: int(k.split("_")[1]))


def _gabung_ke_state_terbaru(state_lokal: dict, field_timpa=(), field_gabung_list=()):
    """Run panjang menyimpan salinan state yang sudah basi. Fungsi ini membaca state TERBARU dari Drive,
    lalu hanya menggabungkan field yang memang diubah run ini (field lain, mis. last_telegram_update_id,
    tidak ikut tertimpa)."""
    def mutator(s):
        if s.get("tanggal") != state_lokal.get("tanggal"):
            return  # state sudah diganti hari/produksi lain, jangan dicampur
        for vid_key, lokal in state_lokal.get("video", {}).items():
            tujuan = s.get("video", {}).get(vid_key)
            if tujuan is None:
                continue
            for f in field_timpa:
                if f in lokal:
                    tujuan[f] = lokal[f]
            for f in field_gabung_list:
                tujuan[f] = sorted(set(tujuan.get(f, [])) | set(lokal.get(f, [])))

    hasil = drive_sheets.update_state(mutator)
    if not hasil:   # state di Drive hilang -> simpan salinan lokal supaya tidak kehilangan progres
        drive_sheets.simpan_state(state_lokal)


_BROWSER_SIAP = False


def _pastikan_browser():
    """Tahap cek_telegram tidak mengunduh browser (agar run 15-menitan ringan); unduh hanya saat /ulang."""
    global _BROWSER_SIAP
    if not _BROWSER_SIAP:
        subprocess.run([sys.executable, "-m", "camoufox", "fetch"], check=False)
        _BROWSER_SIAP = True


# ---------------------------------------------------------------------------
# Tahap 1 - Naskah
# ---------------------------------------------------------------------------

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

    ringkasan_pagi = []
    gagal = []

    for item in ide_list:
        nomor = len(state["video"]) + 1
        try:
            hasil_ai = gemini_brain.buat_naskah_dan_metadata(item["ide"])
        except Exception as e:
            gagal.append(f"- {item['ide'][:60]}: {str(e)[:150]}")
            continue

        state["video"][f"video_{nomor}"] = {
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
        ringkasan_pagi.append(f"{nomor}. {hasil_ai['judul']}")

    if not state["video"]:
        telegram_bot.kirim_pesan("Tahap naskah GAGAL total, tidak ada naskah yang jadi:\n" + "\n".join(gagal))
        sys.exit(1)

    # State disimpan DULU; status ide di Sheets baru diubah setelahnya,
    # supaya ide tidak tertahan di DIPROSES tanpa state.
    drive_sheets.simpan_state(state)
    for data in state["video"].values():
        drive_sheets.update_status_ide(data["row_num"], "DIPROSES", tgl_hari_ini)

    pesan = [f"Produksi Dini Hari Dimulai ({tgl_hari_ini})",
             f"{len(state['video'])} naskah siap:\n"] + ringkasan_pagi
    if gagal:
        pesan.append("\nNaskah gagal dibuat (tetap BELUM di Sheets):\n" + "\n".join(gagal))
    telegram_bot.kirim_pesan("\n".join(pesan))


# ---------------------------------------------------------------------------
# Tahap 2 - Produksi klip di Flow
# ---------------------------------------------------------------------------

async def tahap_2_produksi_klip():
    state = drive_sheets.baca_state()
    if not state.get("video"):
        telegram_bot.kirim_pesan("Tahap Flow dilewati: state kosong. Jalankan tahap naskah dulu.")
        return

    kunci_video = _urut_kunci_video(state)
    telegram_bot.kirim_pesan(f"Tahap Flow dimulai: {len(kunci_video)} video x {config.KLIP_PER_VIDEO} klip.")

    karakter_path = "/tmp/karakter_master.png"
    if not drive_sheets.download_file_by_name("karakter_master.png", "aset_tetap", karakter_path):
        telegram_bot.kirim_pesan("Error Kritis: File karakter_master.png tidak ditemukan di folder aset_tetap!")
        return

    outfit_paths = {}
    outfit_terpakai = []
    for vid_key in kunci_video:
        vid_idx = int(vid_key.split("_")[1])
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
    rev_id = drive_sheets.get_subfolder_id(drive_sheets.get_services()[0], "review_klip")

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
                if gagal_beruntun >= config.CIRCUIT_BREAKER_LIMIT and not circuit_tripped:
                    circuit_tripped = True
                    telegram_bot.kirim_pesan(
                        f"CIRCUIT BREAKER AKTIF! Terjadi {gagal_beruntun} kegagalan beruntun di Google Flow (terakhir pada {akun_id}). Proses dihentikan otomatis."
                    )
                return

            gagal_beruntun = 0
            if not camoufox_worker.buat_srt_via_hf(mp4_path, srt_path):
                with open(srt_path, "w", encoding="utf-8") as f:
                    f.write(f"1\n00:00:00,000 --> 00:00:10,000\n{dialog}\n")

            drive_sheets.upload_file(mp4_path, vid_key, parent_id=rev_id)
            drive_sheets.upload_file(srt_path, vid_key, parent_id=rev_id)

            if seg_idx not in state["video"][vid_key]["klip_selesai"]:
                state["video"][vid_key]["klip_selesai"].append(seg_idx)

    async def proses_klip_aman(vid_idx: int, seg_idx: int, dialog: str):
        try:
            await proses_klip(vid_idx, seg_idx, dialog)
        except Exception as e:
            print(f"Error tak terduga video_{vid_idx} klip {seg_idx}: {type(e).__name__}: {e}")

    tasks = []
    for vid_key in kunci_video:
        vid_idx = int(vid_key.split("_")[1])
        for seg in state["video"][vid_key]["naskah"]["segmen"]:
            tasks.append(proses_klip_aman(vid_idx, seg["nomor"], seg["dialog"]))

    await asyncio.gather(*tasks)

    _gabung_ke_state_terbaru(state, field_timpa=("outfit_file",), field_gabung_list=("klip_selesai",))

    baris = ["Tahap Flow selesai."]
    for vid_key in kunci_video:
        baris.append(f"{vid_key}: {len(state['video'][vid_key]['klip_selesai'])}/{config.KLIP_PER_VIDEO} klip")
    telegram_bot.kirim_pesan("\n".join(baris))


# ---------------------------------------------------------------------------
# Tahap 3 - Laporan pagi
# ---------------------------------------------------------------------------

def tahap_3_laporan_pagi():
    state = drive_sheets.baca_state()
    if not state.get("video"):
        telegram_bot.kirim_pesan("Laporan pagi: belum ada produksi hari ini (state kosong).")
        return

    for vid_key in _urut_kunci_video(state):
        data = state["video"][vid_key]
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


# ---------------------------------------------------------------------------
# Tahap 3b - Perintah Telegram (/ping, /status, /batal, /ulang)
# ---------------------------------------------------------------------------

def _teks_status(state: dict) -> str:
    if not state.get("video"):
        return "Belum ada produksi hari ini."
    baris = [f"Status produksi {state.get('tanggal')}:"]
    for vid_key in _urut_kunci_video(state):
        d = state["video"][vid_key]
        tambahan = " [BATAL UPLOAD]" if d.get("batal_upload") else ""
        baris.append(
            f"{vid_key.split('_')[1]}. {d['naskah']['judul']} | klip {len(d.get('klip_selesai', []))}/6 | "
            f"claude: {d.get('status_claude')} | dijadwalkan: {'ya' if d.get('sudah_dijadwalkan') else 'belum'}{tambahan}"
        )
    return "\n".join(baris)


async def tahap_3b_cek_koreksi_telegram():
    state = drive_sheets.baca_state()
    if not state:
        return

    last_id = state.get("last_telegram_update_id", 0)
    perintah_list, new_last_id = telegram_bot.cek_perintah_terbaru(last_id)

    if new_last_id != last_id:
        # Simpan penanda update SEGERA agar perintah tidak diproses dua kali walau proses di bawah lama/gagal
        def set_id(s):
            s["last_telegram_update_id"] = new_last_id
        drive_sheets.update_state(set_id)

    for cmd in perintah_list:
        parts = cmd.split()

        if parts[0] == "/ping":
            telegram_bot.kirim_pesan("pong - jalur Telegram berfungsi.")

        elif parts[0] == "/status":
            telegram_bot.kirim_pesan(_teks_status(drive_sheets.baca_state()))

        elif parts[0] == "/batal" and len(parts) >= 2:
            vid_num = parts[1].replace("video", "")
            vid_key = f"video_{vid_num}"
            if vid_key in state.get("video", {}):
                def tandai(s, k=vid_key):
                    if k in s.get("video", {}):
                        s["video"][k]["batal_upload"] = True
                drive_sheets.update_state(tandai)
                telegram_bot.kirim_pesan(f"Video {vid_num} ditandai BATAL UPLOAD sesuai perintah Anda.")
            else:
                telegram_bot.kirim_pesan(f"Video {vid_num} tidak ditemukan di produksi hari ini.")

        elif parts[0] == "/ulang" and len(parts) >= 3:
            try:
                vid_num = int(parts[1].replace("video", ""))
                seg_num = int(parts[2].replace("klip", ""))
            except ValueError:
                telegram_bot.kirim_pesan("Format salah. Contoh: /ulang 1 3  (video 1, klip 3)")
                continue
            vid_key = f"video_{vid_num}"
            if vid_key not in state.get("video", {}) or not (1 <= seg_num <= 6):
                telegram_bot.kirim_pesan(f"Video {vid_num} klip {seg_num} tidak valid.")
                continue

            telegram_bot.kirim_pesan(f"Merender ulang Video {vid_num} Klip {seg_num}...")
            _pastikan_browser()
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
                if not camoufox_worker.buat_srt_via_hf(mp4_out, srt_out):
                    with open(srt_out, "w", encoding="utf-8") as f:
                        f.write(f"1\n00:00:00,000 --> 00:00:10,000\n{dialog}\n")
                rev_id = drive_sheets.get_subfolder_id(drive_sheets.get_services()[0], "review_klip")
                drive_sheets.upload_file(mp4_out, vid_key, parent_id=rev_id, custom_name=f"clip_{seg_num}.mp4")
                drive_sheets.upload_file(srt_out, vid_key, parent_id=rev_id, custom_name=f"clip_{seg_num}.srt")
                telegram_bot.kirim_pesan(f"Video {vid_num} Klip {seg_num} berhasil diperbarui!")
            else:
                telegram_bot.kirim_pesan(f"Render ulang Video {vid_num} Klip {seg_num} gagal. Lihat log GitHub Actions.")


# ---------------------------------------------------------------------------
# Tahap 4 - Perakitan akhir (alur asli dipertahankan)
# ---------------------------------------------------------------------------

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

    async def proses_aman(vid_idx: int):
        try:
            await proses_satu_claude(vid_idx)
        except Exception as e:
            print(f"Error tak terduga tahap claude video_{vid_idx}: {type(e).__name__}: {e}")
            telegram_bot.kirim_pesan(f"Error tahap Claude video {vid_idx}: {type(e).__name__}: {str(e)[:200]}")

    tasks = [proses_aman(int(k.split("_")[1])) for k in _urut_kunci_video(state)]
    await asyncio.gather(*tasks)
    _gabung_ke_state_terbaru(state, field_timpa=("status_claude", "stop_time"))


# ---------------------------------------------------------------------------
# Tahap 5 - Jadwalkan upload ke Zernio
# ---------------------------------------------------------------------------

def tahap_5_upload_zernio(gelombang: int):
    state = drive_sheets.baca_state()
    if not state.get("video"):
        return

    slot_gelombang_1 = [16, 18, 20, 22, 23]
    idx_slot = 0
    laporan = [f"Jadwal Upload Zernio (Gelombang {gelombang})"]

    for vid_key in _urut_kunci_video(state):
        vid_idx = int(vid_key.split("_")[1])
        data = state["video"].get(vid_key)
        if not data or data.get("batal_upload") or data.get("sudah_dijadwalkan"):
            continue

        status_c = data.get("status_claude", "")
        cocok_gel_1 = (gelombang == 1 and status_c in ["BERES_SESI_1", "BERES_SESI_2"])
        cocok_gel_2 = (gelombang == 2 and status_c == "BERES_SESI_3")

        if cocok_gel_1 or cocok_gel_2:
            nama_file = f"{state['tanggal']}_video_{vid_idx}.mp4"
            local_mp4 = f"/tmp/{nama_file}"
            if not drive_sheets.download_file_by_name(nama_file, "hasil_final", local_mp4):
                laporan.append(f"Video {vid_idx}: file {nama_file} tidak ditemukan di hasil_final")
                continue

            jam_target = slot_gelombang_1[idx_slot % len(slot_gelombang_1)] if gelombang == 1 else 24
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

    _gabung_ke_state_terbaru(state, field_timpa=("sudah_dijadwalkan",))
    if len(laporan) > 1:
        telegram_bot.kirim_pesan("\n".join(laporan))


# ---------------------------------------------------------------------------
# Titik masuk
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    aksi = sys.argv[1] if len(sys.argv) > 1 else ""
    print(f"[ORKESTRATOR] Aksi: {aksi} | TOTAL_VIDEO_HARIAN={config.TOTAL_VIDEO_HARIAN}")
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
    elif aksi == "tes_telegram":
        sys.exit(0 if telegram_bot.diagnosa() else 1)
    else:
        print(f"Aksi tidak dikenal: '{aksi}'")
        sys.exit(1)
