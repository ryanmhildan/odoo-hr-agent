"""Pencarian hybrid (vektor + BM25) atas dokumen kebijakan, DENGAN hak akses Odoo.

Di-port dari proyek hybrid-rag-hr-assistant (app/rag.py, fungsi cari), dengan satu
perbedaan penting soal hak akses:

  Proyek 1 : filter akses dikirim sebagai parameter `peran` dari pemanggil (bisa dipalsukan).
  Sekarang : daftar potongan yang boleh dibaca diambil lewat ORM dengan env user yang login,
             jadi record rule Odoo yang menentukan. SQL pgvector hanya menghitung jarak untuk
             id-id yang SUDAH lolos record rule (WHERE id = ANY(...)).

Ambang dan aturan lain sama dengan proyek 1 (sudah diukur di sana):
  - jarak cosine <= 0,75 ATAU cakupan kata kunci >= 0,8 agar dianggap relevan;
  - RRF menggabungkan peringkat vektor dan BM25;
  - potongan dengan cakupan >= 0,8 didahulukan (menambal kelemahan RRF).
"""
from dataclasses import dataclass

from .bm25 import BM25, gabung_rrf
from .embedding import embed, sebagai_literal

JUMLAH_POTONGAN = 4
JUMLAH_KANDIDAT = 10
BATAS_JARAK = 0.75
BATAS_CAKUPAN = 0.8


@dataclass
class Sumber:
    nomor: int
    potongan_id: int
    judul: str
    nomor_dokumen: str
    bagian: str
    akses: str
    teks: str
    jarak: float
    cakupan: float


def cari(env, pertanyaan: str, mode: str = "hybrid") -> list[Sumber]:
    # 1. Hak akses: hanya potongan yang lolos record rule user ini.
    potongan = env["hr.kebijakan.potongan"].search([("dokumen_aktif", "=", True)])
    if not potongan:
        return []
    data = {p.id: p for p in potongan}
    ids = list(data)

    # 2. Pencarian makna (pgvector). `<=>` = jarak cosine. Dibatasi ke id yang boleh dibaca.
    vektor = sebagai_literal(embed([pertanyaan])[0])
    env.cr.execute("""SELECT id, embedding <=> %s::vector AS jarak FROM hr_kebijakan_potongan
                       WHERE id = ANY(%s) AND embedding IS NOT NULL ORDER BY jarak LIMIT %s""",
                   (vektor, ids, JUMLAH_KANDIDAT))
    hasil_vektor = env.cr.fetchall()
    urutan = [i for i, _ in hasil_vektor]
    cakupan: dict[int, float] = {}

    if mode == "hybrid":
        # 3. Pencarian kata kunci (BM25), dibangun dari potongan yang boleh dibaca saja.
        teks = [data[i].teks for i in ids]
        indeks = BM25(teks)
        skor, cocok = indeks.skor(pertanyaan), indeks.cakupan(pertanyaan)
        urut_bm25 = sorted((n for n in range(len(ids)) if skor[n] > 0), key=lambda n: -skor[n])[:JUMLAH_KANDIDAT]
        for n in urut_bm25:
            cakupan[ids[n]] = cocok[n]
        urutan = gabung_rrf(urutan, [ids[n] for n in urut_bm25])
        urutan.sort(key=lambda i: cakupan.get(i, 0) < BATAS_CAKUPAN)  # urutan stabil

    # Jarak untuk semua kandidat (termasuk yang hanya ditemukan BM25).
    env.cr.execute("SELECT id, embedding <=> %s::vector FROM hr_kebijakan_potongan WHERE id = ANY(%s)",
                   (vektor, urutan))
    jarak = dict(env.cr.fetchall())

    sumber = []
    for i in urutan:
        if jarak.get(i) is not None and (jarak[i] <= BATAS_JARAK or cakupan.get(i, 0) >= BATAS_CAKUPAN):
            p = data[i]
            sumber.append(Sumber(len(sumber) + 1, p.id, p.dokumen_id.name, p.dokumen_id.nomor or "-", p.bagian,
                                 p.akses, p.teks, round(float(jarak[i]), 3), round(cakupan.get(i, 0), 2)))
        if len(sumber) == JUMLAH_POTONGAN:
            break
    return sumber
