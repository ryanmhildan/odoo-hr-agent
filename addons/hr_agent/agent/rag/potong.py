"""Memotong dokumen kebijakan menjadi potongan (chunk). Di-port dari proyek hybrid-rag-hr-assistant.

Dokumen peraturan tersusun per pasal, jadi memotong per judul bagian (## ...) menjaga
satu aturan tetap utuh dalam satu potongan. Dokumen tanpa judul bagian dipotong per
ukuran dengan tumpang tindih agar kalimat di perbatasan tidak hilang.
"""
import re


def baca_markdown(teks: str) -> tuple[dict, str]:
    """Pisahkan metadata (blok --- di atas) dari isi dokumen."""
    meta = {}
    cocok = re.match(r"^---\n(.*?)\n---\n", teks, re.S)
    if cocok:
        for baris in cocok.group(1).splitlines():
            kunci, _, nilai = baris.partition(":")
            meta[kunci.strip()] = nilai.strip()
        teks = teks[cocok.end():]
    return meta, teks


def potong_per_bagian(teks: str) -> list[tuple[str, str]]:
    """[(judul_bagian, isi_bagian)]. Satu bagian (## ...) = satu potongan."""
    hasil = []
    for blok in re.split(r"\n(?=## )", teks.replace("\r\n", "\n")):
        blok = blok.strip()
        if not blok.startswith("## "):
            continue  # judul utama dokumen (# ...) dilewati
        hasil.append((blok.splitlines()[0].lstrip("# ").strip(), blok))
    return hasil or potong_ukuran(teks, "Bagian")


def potong_ukuran(isi: str, label: str, ukuran: int = 1000, tumpang: int = 150) -> list[tuple[str, str]]:
    hasil = []
    for mulai in range(0, len(isi), ukuran - tumpang):
        potongan = isi[mulai:mulai + ukuran]
        if potongan.strip():
            hasil.append((f"{label} {len(hasil) + 1}", potongan))
    return hasil
