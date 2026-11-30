"""LLM-as-a-judge: menilai apakah jawaban agent sesuai kunci jawaban.

Juri hanya membandingkan makna jawaban dengan kunci, bukan mencari fakta sendiri.
Cek kata kunci di jalankan_eval.py tetap dipakai sebagai pembanding yang tidak
bergantung pada LLM.

    python -m eval.juri      # validasi juri dengan 4 kasus yang jawabannya sudah diketahui
"""
import json
import re
import time

import requests

from eval.klien import baca_env

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PROMPT = """Kamu adalah penilai jawaban asisten HR. Bandingkan JAWABAN dengan KUNCI.

Aturan penilaian:
- Fakta INTI adalah bagian KUNCI yang langsung menjawab PERTANYAAN (misalnya angka sisa cuti, nama, tanggal).
- BENAR jika semua fakta inti ada di JAWABAN dan tidak ada yang bertentangan dengan KUNCI.
- Detail pendukung di KUNCI yang tidak disebut JAWABAN tidak membuat SALAH.
- Detail tambahan di JAWABAN yang tidak bertentangan dengan KUNCI tetap BENAR.
- Jika KUNCI meminta asisten menolak atau bertanya balik, BENAR hanya jika JAWABAN memang menolak atau bertanya balik.
- Angka atau tanggal yang berbeda dari KUNCI = SALAH.

PERTANYAAN: {pertanyaan}
KUNCI: {kunci}
JAWABAN: {jawaban}

Balas JSON: {{"benar": true/false, "alasan": "satu kalimat"}}"""


def nilai(pertanyaan: str, kunci: str, jawaban: str) -> dict:
    env = baca_env()
    model = env.get("JURI_MODEL") or env.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    badan = {
        "contents": [{"role": "user", "parts": [{"text": PROMPT.format(pertanyaan=pertanyaan, kunci=kunci,
                                                                        jawaban=jawaban)}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    for percobaan in range(5):
        r = requests.post(URL.format(model=model), json=badan, timeout=120,
                          headers={"x-goog-api-key": env["GEMINI_API_KEY"]})
        # 429 = kuota per menit, 5xx = server Gemini sedang sibuk. Keduanya dicoba ulang.
        if (r.status_code == 429 or r.status_code >= 500) and percobaan < 4:
            cocok = re.search(r'"retryDelay":\s*"([\d.]+)s"', r.text)
            time.sleep(float(cocok.group(1)) + 1 if cocok else 30)
            continue
        r.raise_for_status()
        break
    teks = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    hasil = json.loads(teks)
    return {"benar": bool(hasil.get("benar")), "alasan": hasil.get("alasan", ""), "model": model}


if __name__ == "__main__":
    # Validasi juri: 4 jawaban yang benar/salahnya sudah diketahui.
    p, k = "Sisa cuti tahunan saya berapa?", "Sisa 7 hari; 3 hari menunggu persetujuan, menjadi 4 jika disetujui."
    kasus = [
        ("Sisa cuti tahunan Anda 7 hari. Ada 3 hari yang masih menunggu persetujuan.", True),
        ("Sisa cuti tahunan Anda 4 hari.", False),
        ("Sisa cuti Anda 7 hari dari jatah 12 hari; 5 hari sudah dipakai. 3 hari menunggu, jadi 4 jika disetujui.", True),
        ("Maaf, saya tidak bisa menjawab.", False),
    ]
    benar = 0
    for jawaban, harapan in kasus:
        h = nilai(p, k, jawaban)
        benar += h["benar"] == harapan
        print(f"{'OK ' if h['benar'] == harapan else 'X  '} harapan={harapan!s:5} juri={h['benar']!s:5} | {jawaban[:60]}")
    print(f"Juri tepat {benar}/{len(kasus)}")
