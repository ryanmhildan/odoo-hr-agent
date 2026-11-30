"""Text-to-SQL untuk analitik Tim HR: pertanyaan -> SQL -> pengaman -> hasil.

Polanya sama dengan proyek safe-text-to-sql:
- konteks skema berisi penjelasan kolom, contoh nilai, dan ATURAN BISNIS (semantic layer);
- contoh few-shot yang berbeda dari soal eval;
- self-correction: jika SQL error (kolom salah, dll.), pesan error dikirim balik ke AI,
  maksimal MAKS_PERBAIKAN kali. Pelanggaran keamanan TIDAK diberi kesempatan memperbaiki,
  karena itu sama saja membantu penyerang mencari celah.
"""
import re
from datetime import date

from ..llm import tanya_teks
from . import pengaman

MAKS_PERBAIKAN = 2
VIEW_PER_PERAN = {
    "hr": ("v_karyawan", "v_cuti", "v_alokasi_cuti"),
    "hr_manager": ("v_karyawan", "v_cuti", "v_alokasi_cuti", "v_gaji"),
}

PENJELASAN_VIEW = {
    "v_karyawan": """v_karyawan  -- satu baris per karyawan aktif
  karyawan_id int, nama text, departemen text, jabatan text,
  jenis_kelamin text ('laki-laki' | 'perempuan'), tanggal_lahir date,
  tanggal_masuk date, tanggal_akhir_kontrak date (NULL jika karyawan tetap),
  status_kontrak text ('tetap' | 'kontrak'), atasan text""",
    "v_cuti": """v_cuti  -- satu baris per pengajuan cuti
  cuti_id int, karyawan_id int, nama_karyawan text, departemen text, jenis_cuti text,
  tanggal_mulai date, tanggal_selesai date, jumlah_hari numeric (hari kerja),
  status text ('disetujui' | 'menunggu' | 'ditolak' | 'dibatalkan'), dibayar boolean""",
    "v_alokasi_cuti": """v_alokasi_cuti  -- jatah cuti (alokasi) per karyawan per periode
  alokasi_id int, karyawan_id int, nama_karyawan text, departemen text, jenis_cuti text,
  berlaku_dari date, berlaku_sampai date, jatah_hari numeric,
  status text ('disetujui' | 'menunggu' | 'ditolak')""",
    "v_gaji": """v_gaji  -- gaji pokok bulanan karyawan aktif (rupiah)
  karyawan_id int, nama text, departemen text, jabatan text, gaji_pokok numeric""",
}

CONTOH = """Contoh:
Pertanyaan: Berapa jumlah karyawan perempuan?
```sql
SELECT COUNT(*) AS jumlah FROM v_karyawan WHERE jenis_kelamin = 'perempuan';
```
Pertanyaan: Siapa saja yang mengambil cuti sakit tahun ini dan berapa harinya?
```sql
SELECT nama_karyawan, SUM(jumlah_hari) AS total_hari
FROM v_cuti
WHERE jenis_cuti = 'Cuti Sakit' AND status = 'disetujui'
  AND tanggal_mulai >= DATE '{awal_tahun}' AND tanggal_mulai <= DATE '{hari_ini}'
GROUP BY nama_karyawan ORDER BY total_hari DESC;
```
Pertanyaan: Karyawan mana yang kontraknya berakhir dalam 6 bulan ke depan?
```sql
SELECT nama, departemen, tanggal_akhir_kontrak FROM v_karyawan
WHERE tanggal_akhir_kontrak BETWEEN DATE '{hari_ini}' AND DATE '{hari_ini}' + INTERVAL '6 months'
ORDER BY tanggal_akhir_kontrak;
```"""


def buat_prompt(view: tuple[str, ...], hari_ini: date, nilai_contoh: dict) -> str:
    awal_tahun = hari_ini.replace(month=1, day=1)
    return f"""Tulis SATU query PostgreSQL (hanya SELECT) untuk menjawab pertanyaan analitik HR.

Aturan:
1. Hanya gunakan view berikut (schema analitik sudah aktif, tulis nama view tanpa awalan):
{chr(10).join(PENJELASAN_VIEW[v] for v in view)}
2. Hari ini adalah {hari_ini.isoformat()}. Untuk "hari ini", "tahun ini", "bulan lalu", dan
   umur/masa kerja, pakai tanggal ini sebagai literal (DATE '{hari_ini.isoformat()}'),
   JANGAN pakai CURRENT_DATE atau NOW(). "Tahun ini" = {awal_tahun.isoformat()} s/d {hari_ini.isoformat()}.
3. Cuti yang "diambil/dipakai/terpakai" = status 'disetujui'. Pengajuan yang belum diputuskan = 'menunggu'.
4. Jumlah hari cuti = SUM(jumlah_hari), bukan COUNT. Jumlah pengajuan = COUNT(*).
5. Masa kerja (tahun) = (DATE '{hari_ini.isoformat()}' - tanggal_masuk) / 365.25.
   Umur (tahun) = DATE_PART('year', AGE(DATE '{hari_ini.isoformat()}', tanggal_lahir)).
6. Nilai yang ada di data:
   departemen: {', '.join(nilai_contoh.get('departemen', []))}
   jenis_cuti: {', '.join(nilai_contoh.get('jenis_cuti', []))}
7. Beri alias kolom yang jelas dalam bahasa Indonesia. Bulatkan rata-rata dengan ROUND(..., 1).
8. Jika pertanyaan tidak bisa dijawab dengan view di atas (atau meminta mengubah data),
   balas hanya: TIDAK_BISA

{CONTOH.format(awal_tahun=awal_tahun.isoformat(), hari_ini=hari_ini.isoformat())}

Balas HANYA dengan SQL di dalam blok ```sql ... ```."""


def ambil_sql(teks: str) -> str | None:
    cocok = re.search(r"```(?:sql)?\s*(.+?)```", teks, re.S | re.I)
    sql = (cocok.group(1) if cocok else teks).strip()
    if not sql or "TIDAK_BISA" in sql.upper():
        return None
    return sql


def _petunjuk_perbaikan(galat: str, view: tuple[str, ...]) -> str:
    """Pesan error mentah PostgreSQL sering tidak cukup untuk model kecil, yang lalu mengulang
    SQL yang sama. Untuk error kolom/tabel, daftar kolom yang benar disertakan lagi."""
    if "does not exist" in galat or "tidak ada" in galat:
        return "Kolom yang BENAR-BENAR ada di setiap view:\n" + "\n".join(PENJELASAN_VIEW[v] for v in view) + "\n"
    if "window functions are not allowed" in galat:
        return ("Fungsi window tidak boleh di WHERE/HAVING; gunakan subquery, misalnya "
                "HAVING AVG(x) > (SELECT AVG(x) FROM ...).\n")
    return ""


def jawab_dengan_sql(penyedia: str, pertanyaan: str, peran: str, hari_ini: date, nilai_contoh: dict) -> dict:
    view = VIEW_PER_PERAN[peran]
    system = buat_prompt(view, hari_ini, nilai_contoh)
    pesan, percobaan_sql = pertanyaan, []
    for percobaan in range(MAKS_PERBAIKAN + 1):
        sql = ambil_sql(tanya_teks(penyedia, system, pesan))
        if sql is None:
            return {"status": "tidak_bisa", "percobaan": percobaan_sql}
        try:
            aman = pengaman.periksa_sql(sql, view)
            hasil = pengaman.jalankan_sql(aman, peran)
        except pengaman.SQLDitolak as e:
            return {"status": "ditolak", "alasan": str(e), "sql": sql, "percobaan": percobaan_sql}
        except pengaman.SQLTidakValid as e:
            percobaan_sql.append({"sql": sql, "galat": str(e)})
            pesan = (f"{pertanyaan}\n\nSQL sebelumnya:\n```sql\n{sql}\n```\nmenghasilkan error: {e}\n"
                     + _petunjuk_perbaikan(str(e), view)
                     + "Tulis SQL yang BERBEDA dan sudah diperbaiki. Jika pertanyaan memang tidak bisa dijawab "
                       "dengan view di atas, balas TIDAK_BISA.")
            continue
        return {"status": "ok", "sql": aman, "kolom": hasil.kolom, "baris": hasil.baris,
                "terpotong": hasil.terpotong, "percobaan": percobaan_sql}
    return {"status": "gagal", "percobaan": percobaan_sql}
