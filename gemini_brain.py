import json
import time
import requests
import config

_DOT = chr(46)
_BASE_NVIDIA = f"https://integrate{_DOT}api{_DOT}nvidia{_DOT}com/v1"
_CHAT_URL = f"{_BASE_NVIDIA}/chat/completions"
_MODELS_URL = f"{_BASE_NVIDIA}/models"


def ambil_model_aktif(headers: dict) -> list:
    prioritas = [
        "nvidia/nemotron-3.5-lightning-30b-a3b",
        "deepseek-ai/deepseek-v4.1-flash",
        "nvidia/nemotron-3-ultra-550b-a55b"
    ]
    try:
        r = requests.get(_MODELS_URL, headers=headers, timeout=20)
        if r.status_code == 200:
            data = r.json().get("data", [])
            tersedia = [m["id"] for m in data if "id" in m]
            hasil = [m for m in prioritas if m in tersedia]
            kandidat_lain = [
                m for m in tersedia
                if any(k in m.lower() for k in ["nemotron-3", "deepseek-v4", "kimi-k3", "qwen3", "llama-4"])
                and not any(x in m.lower() for x in ["embed", "rerank", "parse", "ocr", "safety", "transcribe", "guard", "reasoning", "omni", "vl"])
            ]
            for k in kandidat_lain:
                if k not in hasil:
                    hasil.append(k)
            if hasil:
                return hasil[:5]
    except Exception:
        pass
    return prioritas


def validasi_naskah(data: dict) -> dict:
    """Memastikan struktur JSON sesuai yang dibutuhkan tahap berikutnya; melempar ValueError bila tidak."""
    if not isinstance(data, dict):
        raise ValueError("Hasil bukan objek JSON")
    segmen = data.get("segmen")
    if not isinstance(segmen, list) or len(segmen) != 6:
        raise ValueError(f"Jumlah segmen harus 6, didapat {len(segmen) if isinstance(segmen, list) else 'bukan list'}")
    for i, seg in enumerate(segmen, start=1):
        if not isinstance(seg, dict) or not str(seg.get("dialog", "")).strip():
            raise ValueError(f"Segmen {i} tidak punya dialog")
        seg["nomor"] = i
        seg["dialog"] = str(seg["dialog"]).strip()
    data["judul"] = str(data.get("judul") or "Tanpa Judul").strip()
    data["caption_sosmed"] = str(data.get("caption_sosmed") or data["judul"]).strip()
    tags = data.get("hashtags")
    data["hashtags"] = [str(t) for t in tags] if isinstance(tags, list) else []
    return data


def buat_naskah_dan_metadata(ide_topik: str) -> dict:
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

Keluarkan HANYA format JSON valid dengan struktur persis berikut tanpa teks tambahan atau markdown:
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

    headers = {
        "Authorization": f"Bearer {config.GEMINI_API_KEY}",
        "Content-Type": "application/json"
    }

    daftar_model = ambil_model_aktif(headers)
    error_terakhir = None

    for model_name in daftar_model:
        payload = {
            "model": model_name,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.7,
            "max_tokens": 4096
        }
        for _ in range(2):
            try:
                resp = requests.post(_CHAT_URL, headers=headers, json=payload, timeout=60)
                if resp.status_code == 200:
                    msg = resp.json()["choices"][0]["message"]
                    teks = (msg.get("content") or "").strip()
                    if not teks:
                        error_terakhir = f"[{model_name}] Konten kosong (kehabisan token)"
                        continue
                    if "</think>" in teks:
                        teks = teks.split("</think>")[-1].strip()
                    if teks.startswith("```"):
                        teks = teks.strip("`").replace("json\n", "", 1).strip()
                    start_idx = teks.find("{")
                    end_idx = teks.rfind("}")
                    if start_idx != -1 and end_idx != -1:
                        teks = teks[start_idx:end_idx + 1]
                    hasil = validasi_naskah(json.loads(teks))
                    print(f"[NASKAH] Berhasil memakai model {model_name}")
                    return hasil
                error_terakhir = f"[{model_name}] HTTP {resp.status_code}: {resp.text[:200]}"
            except Exception as e:
                error_terakhir = f"[{model_name}] {str(e)}"
            time.sleep(3)

    raise RuntimeError(f"Semua model NVIDIA NIM gagal merespons: {error_terakhir}")
