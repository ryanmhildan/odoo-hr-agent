"""BM25: pencarian berdasarkan kata yang sama persis (keyword search).

Di-port tanpa perubahan dari proyek hybrid-rag-hr-assistant (app/bm25.py).

Kenapa perlu, padahal sudah ada pencarian vektor?
Embedding pandai menangkap MAKNA ("cuti menikah" mirip "pernikahan"), tapi lemah pada
istilah persis yang jarang muncul: singkatan (SPL, JKM, PKWT), kode dokumen (PER-HR-002),
atau angka. BM25 kebalikannya: tidak paham sinonim, tapi tepat untuk kata yang sama persis.
Hybrid search memakai keduanya lalu menggabungkan peringkatnya (lihat gabung_rrf).

Rumus BM25 untuk satu kata q di potongan d:
    idf(q) * f * (k1 + 1) / (f + k1 * (1 - b + b * panjang_d / rata2_panjang))
- f    : berapa kali q muncul di d
- idf  : kata yang jarang (muncul di sedikit potongan) bernilai lebih tinggi
- k1   : batas pengaruh pengulangan kata (kata muncul 10x tidak 10x lebih penting)
- b    : koreksi panjang potongan (potongan panjang tidak otomatis menang)
Skor potongan = jumlah skor semua kata pertanyaan.
"""
import math
import re
from collections import Counter

# Kata yang terlalu umum dan tidak membantu membedakan potongan.
STOPWORDS = {
    "yang", "dan", "di", "ke", "dari", "untuk", "dengan", "atau", "ini", "itu", "pada", "dalam",
    "adalah", "akan", "apa", "apakah", "berapa", "bagaimana", "kapan", "siapa", "mana", "kalau",
    "jika", "saya", "aku", "kami", "kita", "anda", "boleh", "bisa", "harus", "perlu", "ada",
    "tidak", "sudah", "belum", "juga", "saja", "lagi", "oleh", "sebagai", "per", "tersebut",
    "karyawan", "perusahaan",  # muncul di hampir semua dokumen HR, jadi tidak membedakan
    "bagian", "pasal",         # kata struktur dokumen, bukan isi
}


def tokenisasi(teks: str) -> list[str]:
    """'Upah lembur SPL-nya 1/173?' -> ['upah', 'lembur', 'spl', 'nya', '1', '173']"""
    return [t for t in re.findall(r"\w+", teks.lower()) if t not in STOPWORDS]


class BM25:
    def __init__(self, dokumen: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.token = [tokenisasi(d) for d in dokumen]
        self.frek = [Counter(t) for t in self.token]
        self.panjang = [len(t) for t in self.token]
        self.rata2 = sum(self.panjang) / len(self.panjang) if self.panjang else 0
        # df = di berapa potongan sebuah kata muncul
        df = Counter(kata for t in self.token for kata in set(t))
        n = len(dokumen)
        self.idf = {kata: math.log(1 + (n - jml + 0.5) / (jml + 0.5)) for kata, jml in df.items()}
        # Kata yang tidak ada di dokumen mana pun dianggap paling langka.
        self.idf_maks = math.log(1 + (n + 0.5) / 0.5)

    def skor(self, pertanyaan: str) -> list[float]:
        kata_tanya = tokenisasi(pertanyaan)
        hasil = []
        for frek, panjang in zip(self.frek, self.panjang):
            s = 0.0
            for q in kata_tanya:
                f = frek.get(q, 0)
                if f:
                    s += self.idf[q] * f * (self.k1 + 1) / (
                        f + self.k1 * (1 - self.b + self.b * panjang / self.rata2))
            hasil.append(s)
        return hasil

    def cakupan(self, pertanyaan: str) -> list[float]:
        """Berapa bagian kata penting pertanyaan yang muncul di tiap potongan (0-1).

        Dibobot idf: kata langka seperti "JHT" lebih menentukan daripada kata umum.
        Skor BM25 mentah tidak bisa dipakai sebagai ambang karena besarnya ikut
        panjang pertanyaan; cakupan selalu berskala 0-1.
        """
        kata_tanya = set(tokenisasi(pertanyaan))
        bobot = {q: self.idf.get(q, self.idf_maks) for q in kata_tanya}
        total = sum(bobot.values())
        if not total:
            return [0.0] * len(self.frek)
        return [sum(w for q, w in bobot.items() if q in frek) / total for frek in self.frek]


def gabung_rrf(*peringkat: list[str], k: int = 60) -> list[str]:
    """Reciprocal Rank Fusion: gabungkan beberapa daftar peringkat menjadi satu.

    Skor tiap potongan = jumlah 1 / (k + posisi) dari setiap daftar.
    Yang dipakai hanya POSISI, bukan nilai skornya, karena jarak cosine (0-2) dan skor BM25
    (0-tak terbatas) skalanya berbeda dan tidak bisa langsung dijumlahkan.
    k=60 adalah nilai standar dari paper aslinya (Cormack dkk., 2009).
    """
    skor: dict[str, float] = {}
    for daftar in peringkat:
        for posisi, id_ in enumerate(daftar, start=1):
            skor[id_] = skor.get(id_, 0) + 1 / (k + posisi)
    return sorted(skor, key=skor.get, reverse=True)
