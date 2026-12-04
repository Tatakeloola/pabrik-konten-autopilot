# pabrik-konten-autopilot

## Urutan uji coba (Actions > Pabrik Konten Autopilot 24 Jam > Run workflow)
1. `tes_telegram`  -> baca log: tertulis penyebab jika pesan tidak masuk (token / chat id salah, belum Start).
2. `naskah`        -> Telegram menerima ringkasan naskah.
3. `flow`          -> Telegram menerima pesan mulai & selesai; jika gagal, ada screenshot + pesan error.
4. `laporan_pagi`, lalu kirim `/ping` dan `/status` ke bot (dibalas dalam <= 15 menit).

## Jumlah video
Default 1 video (6 klip = flow_01..flow_06). Saat 30 akun siap: Settings > Secrets and variables >
Actions > tab Variables > buat `TOTAL_VIDEO_HARIAN` = 5. Tidak perlu mengubah kode.
