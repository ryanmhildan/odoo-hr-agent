"""Satu antarmuka chat + tool calling untuk Ollama dan Gemini.

Setiap penyedia punya format pesan sendiri untuk tool calling:
- Ollama memakai format mirip OpenAI: pesan "assistant" berisi `tool_calls`,
  lalu hasilnya dikirim sebagai pesan ber-role "tool".
- Gemini memakai `functionCall` di dalam `parts` milik role "model", lalu
  hasilnya dikirim sebagai `functionResponse` di role "user".

Kelas di bawah menyembunyikan perbedaan itu. Loop agent (loop.py) cukup memanggil:
    percakapan.kirim()                     -> Balasan(teks, panggilan)
    percakapan.tambah_hasil_tool(...)      -> menyisipkan hasil tool
Loop-nya sendiri ditulis tanpa framework, jadi setiap langkah terlihat.

Dipanggil langsung lewat REST API dengan `requests` (tanpa SDK), supaya tidak perlu
memasang paket tambahan di container Odoo dan format API-nya terlihat apa adanya.
"""
import json
import re
import time
import uuid
from dataclasses import dataclass, field

import requests

from . import konfigurasi as k


@dataclass
class PanggilanTool:
    id: str
    nama: str
    argumen: dict


@dataclass
class Balasan:
    teks: str = ""
    panggilan: list[PanggilanTool] = field(default_factory=list)


class GalatLLM(Exception):
    """LLM tidak bisa dihubungi atau membalas dengan galat.

    Dua pesan dipisah dengan sengaja:
    - str(e): detail teknis (nama host, kode HTTP, isi balasan) untuk log server/admin;
    - e.pesan_user: kalimat ramah untuk layar. Detail teknis tidak dikirim ke browser.
    e.kode: kategori singkat (koneksi, waktu_habis, kuota, sibuk, konfigurasi, lainnya).
    """

    def __init__(self, detail: str, kode: str = "lainnya", pesan_user: str | None = None):
        super().__init__(detail)
        self.kode = kode
        self.pesan_user = pesan_user or "Asisten sedang tidak bisa menjawab. Coba lagi sebentar lagi."


NAMA_PENYEDIA = {"ollama": "Model lokal (Ollama)", "gemini": "Gemini"}
GALAT_HTTP_SIBUK = {500, 502, 503, 504}
GALAT_HTTP_KONFIGURASI = {401, 403, 404}


def _saran_model_lain(penyedia: str) -> str:
    lain = [p for p in NAMA_PENYEDIA if p != penyedia]
    return (f" Sementara itu, Anda bisa memilih model {k.nama_model(lain[0])} di menu model di atas."
            if lain else "")


def galat_koneksi(penyedia: str, e: requests.RequestException, alamat: str) -> GalatLLM:
    """Permintaan tidak pernah mendapat balasan: DNS gagal, server mati, atau waktu habis."""
    nama = NAMA_PENYEDIA.get(penyedia, penyedia)
    detail = f"{nama} tidak bisa dihubungi di {alamat}: {e}"
    if isinstance(e, requests.Timeout):
        return GalatLLM(detail, "waktu_habis",
                        f"{nama} terlalu lama membalas. Coba lagi, atau pecah pertanyaan menjadi lebih singkat."
                        + _saran_model_lain(penyedia))
    sebab = ("Periksa koneksi internet, lalu coba lagi." if penyedia == "gemini"
             else "Kemungkinan layanannya sedang tidak berjalan. Coba lagi, dan hubungi admin jika berlanjut.")
    return GalatLLM(detail, "koneksi", f"{nama} tidak bisa dihubungi. {sebab}" + _saran_model_lain(penyedia))


def galat_http(penyedia: str, status: int, teks: str) -> GalatLLM:
    """Penyedia membalas, tetapi dengan kode galat."""
    nama = NAMA_PENYEDIA.get(penyedia, penyedia)
    detail = f"{nama} membalas HTTP {status}: {teks[:300]}"
    if status == 429:
        return GalatLLM(detail, "kuota", f"Batas pemakaian {nama} sedang tercapai. Tunggu sekitar satu menit, "
                                        "lalu coba lagi." + _saran_model_lain(penyedia))
    if status in GALAT_HTTP_SIBUK:
        return GalatLLM(detail, "sibuk", f"{nama} sedang sibuk atau bermasalah di sisi penyedia. "
                                        "Coba lagi beberapa saat lagi." + _saran_model_lain(penyedia))
    # API key salah/kedaluwarsa (Gemini membalas 400 API_KEY_INVALID) atau model tidak ada.
    if status in GALAT_HTTP_KONFIGURASI or "API_KEY_INVALID" in teks:
        return galat_konfigurasi(penyedia, detail)
    return GalatLLM(detail, "lainnya", f"{nama} membalas dengan galat yang tidak dikenal. Coba lagi; "
                                      "hubungi admin jika berlanjut." + _saran_model_lain(penyedia))


def galat_konfigurasi(penyedia: str, detail: str) -> GalatLLM:
    nama = NAMA_PENYEDIA.get(penyedia, penyedia)
    return GalatLLM(detail, "konfigurasi", f"{nama} belum dikonfigurasi dengan benar di server. "
                                          "Hubungi admin." + _saran_model_lain(penyedia))


def buat_percakapan(penyedia: str, system: str, riwayat: list[dict], pesan: str, alat: list[dict]):
    """riwayat: [{"peran": "user"|"asisten", "teks": "..."}], hanya teks (tanpa jejak tool)."""
    kelas = {"ollama": PercakapanOllama, "gemini": PercakapanGemini}.get(penyedia)
    if not kelas:
        raise galat_konfigurasi(penyedia, f"Penyedia tidak dikenal: {penyedia}")
    return kelas(system, riwayat, pesan, alat)


def tanya_teks(penyedia: str, system: str, pesan: str) -> str:
    """Satu pertanyaan tanpa tool (dipakai Text-to-SQL untuk menulis SQL)."""
    return buat_percakapan(penyedia, system, [], pesan, []).kirim().teks


class PercakapanOllama:
    def __init__(self, system, riwayat, pesan, alat):
        self.model = k.nama_model("ollama")
        self.alat = [{"type": "function", "function": a} for a in alat]
        self.pesan = [{"role": "system", "content": system}]
        for r in riwayat:
            self.pesan.append({"role": "user" if r["peran"] == "user" else "assistant", "content": r["teks"]})
        self.pesan.append({"role": "user", "content": pesan})

    def kirim(self) -> Balasan:
        try:
            badan = {
                "model": self.model, "messages": self.pesan, "stream": False,
                # Suhu rendah: pemilihan tool dan argumen lebih konsisten.
                "options": {"temperature": 0.1, "num_ctx": 8192},
            }
            if self.alat:
                badan["tools"] = self.alat
            r = requests.post(f"{k.ollama_host()}/api/chat", timeout=k.BATAS_WAKTU_LLM, json=badan)
        except requests.RequestException as e:
            raise galat_koneksi("ollama", e, k.ollama_host()) from e
        if r.status_code != 200:
            # Misalnya 404 jika model belum diunduh (`ollama pull`).
            raise galat_http("ollama", r.status_code, r.text)
        pesan = r.json()["message"]
        self.pesan.append(pesan)  # disimpan apa adanya, termasuk tool_calls
        panggilan = [
            PanggilanTool(id=str(i), nama=tc["function"]["name"], argumen=_sebagai_dict(tc["function"].get("arguments")))
            for i, tc in enumerate(pesan.get("tool_calls") or [])
        ]
        return Balasan(teks=(pesan.get("content") or "").strip(), panggilan=panggilan)

    def tambah_hasil_tool(self, panggilan: PanggilanTool, hasil: str):
        self.pesan.append({"role": "tool", "tool_name": panggilan.nama, "content": hasil})


class PercakapanGemini:
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, system, riwayat, pesan, alat):
        self.model = k.nama_model("gemini")
        self.system = system
        # Gemini menolak objek `properties` kosong, jadi tool tanpa parameter dikirim tanpa `parameters`.
        self.alat = [{"functionDeclarations": [
            {kunci: nilai for kunci, nilai in a.items() if not (kunci == "parameters" and not nilai.get("properties"))}
            for a in alat
        ]}]
        self.isi = [{"role": "user" if r["peran"] == "user" else "model", "parts": [{"text": r["teks"]}]}
                    for r in riwayat]
        self.isi.append({"role": "user", "parts": [{"text": pesan}]})
        self._hasil_tertunda = []

    def kirim(self) -> Balasan:
        if self._hasil_tertunda:
            # Semua hasil tool dari satu giliran dikirim bersama dalam satu pesan.
            self.isi.append({"role": "user", "parts": self._hasil_tertunda})
            self._hasil_tertunda = []
        if not k.gemini_api_key():
            raise galat_konfigurasi("gemini", "GEMINI_API_KEY belum diisi di .env")
        badan = {
            "system_instruction": {"parts": [{"text": self.system}]},
            "contents": self.isi,
            "generationConfig": {"temperature": 0.1},
        }
        if self.alat[0]["functionDeclarations"]:
            badan["tools"] = self.alat
        for percobaan in range(4):
            try:
                r = requests.post(self.URL.format(model=self.model), json=badan, timeout=k.BATAS_WAKTU_LLM,
                                  headers={"x-goog-api-key": k.gemini_api_key()})
            except requests.RequestException as e:
                raise galat_koneksi("gemini", e, "generativelanguage.googleapis.com") from e
            # 429 = batas kuota per menit (paket gratis: 15 permintaan/menit). Tunggu lalu ulangi.
            if r.status_code == 429 and percobaan < 3:
                time.sleep(_jeda_dari_error(r.text))
                continue
            break
        if r.status_code != 200:
            raise galat_http("gemini", r.status_code, r.text)
        kandidat = (r.json().get("candidates") or [{}])[0]
        konten = kandidat.get("content") or {"role": "model", "parts": []}
        # Disimpan APA ADANYA. Gemini 3 menyertakan `thoughtSignature` di parts yang wajib
        # dikirim balik di giliran berikutnya, kalau tidak permintaan tool berikutnya ditolak.
        self.isi.append(konten)
        teks, panggilan = [], []
        for bagian in konten.get("parts", []):
            if "functionCall" in bagian:
                fc = bagian["functionCall"]
                panggilan.append(PanggilanTool(id=fc.get("id") or uuid.uuid4().hex[:8], nama=fc["name"],
                                               argumen=fc.get("args") or {}))
            elif "text" in bagian and not bagian.get("thought"):
                teks.append(bagian["text"])
        return Balasan(teks="".join(teks).strip(), panggilan=panggilan)

    def tambah_hasil_tool(self, panggilan: PanggilanTool, hasil: str):
        self._hasil_tertunda.append({"functionResponse": {"name": panggilan.nama, "response": {"hasil": hasil}}})


def _sebagai_dict(argumen) -> dict:
    """Ollama biasanya mengirim argumen sebagai dict, tapi sebagian model mengirim string JSON."""
    if isinstance(argumen, dict):
        return argumen
    try:
        hasil = json.loads(argumen or "{}")
        return hasil if isinstance(hasil, dict) else {}
    except (TypeError, ValueError):
        return {}


def _jeda_dari_error(teks: str) -> float:
    """Ambil saran waktu tunggu (mis. "36s") dari pesan error Gemini. Bawaan 30 detik."""
    cocok = re.search(r'"retryDelay":\s*"([\d.]+)s"', teks) or re.search(r"retry in ([\d.]+)s", teks)
    return float(cocok.group(1)) + 1 if cocok else 30.0
