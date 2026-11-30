"""Pengaturan agent, dibaca dari environment container (file .env lewat docker-compose)."""
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

PENYEDIA = ("ollama", "gemini")
ZONA_WAKTU = ZoneInfo("Asia/Jakarta")

# Batas langkah loop agent: satu langkah = satu panggilan LLM. Mencegah loop tanpa akhir
# (misalnya model terus memanggil tool yang sama) dan membatasi biaya.
MAKS_LANGKAH = 5
# Hasil tool dipotong agar prompt tidak membengkak (model 3B konteksnya terbatas).
MAKS_KARAKTER_HASIL_TOOL = 6000
BATAS_WAKTU_LLM = 120  # detik


def penyedia_bawaan() -> str:
    # Gemini bawaan karena unggul jelas di eval (README). Ollama untuk data yang tidak boleh keluar.
    p = os.getenv("LLM_PROVIDER", "gemini").lower()
    return p if p in PENYEDIA else "gemini"


def nama_model(penyedia: str) -> str:
    bawaan = {"ollama": "qwen2.5:3b", "gemini": "gemini-3.5-flash-lite"}
    return os.getenv(f"{penyedia.upper()}_MODEL") or bawaan[penyedia]


def ollama_host() -> str:
    return os.getenv("OLLAMA_HOST", "http://host.docker.internal:11434").rstrip("/")


def gemini_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "")


def rag_url() -> str:
    return os.getenv("RAG_URL", "http://host.docker.internal:8000").rstrip("/")


def hari_ini() -> date:
    """Tanggal "hari ini" versi agent.

    TANGGAL_ACUAN dikunci (misalnya 2026-11-30) agar pertanyaan seperti "minggu ini"
    punya kunci jawaban yang stabil di eval, sama seperti proyek Text-to-SQL.
    Kosongkan untuk memakai tanggal sungguhan.
    """
    acuan = os.getenv("TANGGAL_ACUAN", "").strip()
    return date.fromisoformat(acuan) if acuan else datetime.now(ZONA_WAKTU).date()
