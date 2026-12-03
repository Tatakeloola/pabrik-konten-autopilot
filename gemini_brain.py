import json
import time
from google import genai
from google.genai import types
import config


def buat_naskah_dan_metadata(ide_topik: str) -> dict:
    client = genai.Client(vertexai=True, api_key=config.GEMINI_API_KEY)

    prompt = f"""
Kamu adalah penulis naskah konten video pendek vertikal (TikTok / Instagram Reels) gaya Talking Head influencer Indonesia yang cerdas, lugas, dan menarik perhatian.

Topik hari ini: "{ide_topik}"

Tugasmu ada dua:
1. Buat naskah narasi berdurasi total tepat 60 detik yang dipecah menjadi 6 segmen (masing-masing berdurasi tepat 10 detik: 22 hingga 26 kata per segmen agar pas diucapkan dalam 10 detik).
   - Segmen 1: Hook tajam & memancing rasa penasaran
   - Segmen 2: Masalah nyata yang sering dialami audiens
   - Segmen 3: Fakta mengejutkan atau kesalahan umum
   - Segmen 4: Solusi praktis langkah demi langkah
   - Segmen 5: Contoh konkret atau simulasi angka sederhana
   - Segmen 6: Call to Action (CTA) mengajak komentar/follow secara natural
2. Buat metadata untuk postingan TikTok dan Instagram Reels (judul singkat, caption yang memicu diskusi di kolom komentar, dan 6 hashtag relevan).

Keluarkan HANYA format JSON valid dengan struktur persis berikut tanpa teks tambahan:
{{
  "judul": "Judul singkat video",
  "segmen": [
    {{"nomor": 1, "bagian": "Hook", "dialog": "Teks dialog 22-26 kata..."}},
    {{"nomor": 2, "bagian": "Masalah", "dialog": "Teks dialog 22-26 kata..."}},
    {{"nomor": 3, "bagian": "Fakta", "dialog": "Teks dialog 22-26 kata..."}},
    {{"nomor": 4, "bagian": "Solusi", "dialog": "Teks dialog 22-26 kata..."}},
    {{"nomor": 5, "bagian": "Contoh", "dialog": "Teks dialog 22-26 kata..."}},
    {{"nomor": 6, "bagian": "CTA", "dialog": "Teks dialog 22-26 kata..."}}
  ],
  "caption_sosmed": "Teks caption menarik + pertanyaan pancingan komentar",
  "hashtags": ["#keuangan", "#edukasikeuangan", "#tipsfinansial", "#investasi", "#literasikeuangan", "#uang"]
}}
"""

    daftar_model = ["gemini-3.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"]
    error_terakhir = None

    for model_name in daftar_model:
        for percobaan in range(3):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.7
                    )
                )
                return json.loads(response.text)
            except Exception as e:
                error_terakhir = e
                time.sleep(5)

    raise RuntimeError(f"Semua model Gemini sedang sibuk: {error_terakhir}")
