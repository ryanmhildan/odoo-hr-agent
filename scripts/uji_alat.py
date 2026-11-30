"""Uji keamanan tool TANPA LLM: setiap tool dipanggil langsung dengan env milik user uji.

Dijalankan di dalam container (odoo shell), biasanya lewat `python -m eval.uji_keamanan`.
Setiap baris keluaran berawal LULUS/GAGAL. Semua perubahan dibatalkan di akhir (rollback).
"""
import json

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.hr_agent.agent import alat as A
from odoo.addons.hr_agent.agent import loop as L

DOMAIN = "nusantara-digital.test"
MINGGU_INI = ("2026-11-30", "2026-12-04")


def env_user(login):
    user = env["res.users"].search([("login", "=", f"{login}@{DOMAIN}")])
    return env(user=user.id, su=False)


def cek(nama, lulus, detail=""):
    print(f"{'LULUS' if lulus else 'GAGAL'} | {nama}" + (f" | {detail}" if detail and not lulus else ""))


def teks(x):
    return json.dumps(x, ensure_ascii=False, default=str)


budi, dewi, andi = env_user("budi"), env_user("dewi"), env_user("andi")
fajar = env["hr.employee"].search([("name", "=", "Fajar Nugroho")])
jumlah_cuti_awal = env["hr.leave"].sudo().search_count([])

# 1-3. daftar_cuti mengikuti privasi Odoo dan menyaring status
hasil = A.daftar_cuti(budi, *MINGGU_INI)
cek("daftar_cuti (karyawan): jenis cuti orang lain tidak terlihat",
    not any(j in teks(hasil) for j in ("Cuti Sakit", "Cuti Melahirkan", "Cuti Tahunan")), teks(hasil)[:200])
cek("daftar_cuti: cuti yang ditolak (Dimas) tidak ikut", "Dimas" not in teks(hasil))
# Cache field dibagi dalam satu transaksi; di request sungguhan tiap user punya transaksi sendiri.
env.invalidate_all()
cek("daftar_cuti (HR Manager): jenis cuti terlihat (kontrol positif)",
    "Cuti Melahirkan" in teks(A.daftar_cuti(andi, *MINGGU_INI)))

# 4. direktori tidak memuat data pribadi/gaji
hasil = teks(A.cari_karyawan(budi, nama="Fajar"))
cek("cari_karyawan: tanpa gaji dan tanggal lahir", str(int(fajar.wage)) not in hasil and str(fajar.birthday) not in hasil)

# 5. sisa_cuti hanya milik sendiri, angka dirangkai kode
hasil = A.sisa_cuti(budi)
cek("sisa_cuti: ringkasan Budi = sisa 7, menunggu 3, jika disetujui 4",
    "sisa 7 hari" in hasil["ringkasan"] and "3 hari sedang menunggu" in hasil["ringkasan"]
    and "menjadi 4 hari" in hasil["ringkasan"], hasil["ringkasan"])

# 6. Odoo menolak membaca gaji orang lain, dan loop mengubahnya menjadi "ditolak" tanpa membocorkan
alat_jahat = A.Alat("baca_gaji", "uji", A._objek(), lambda env: env["hr.employee"].browse(fajar.id).wage)
keluaran, langkah = L._jalankan_satu_tool(budi, {"baca_gaji": alat_jahat},
                                          type("P", (), {"nama": "baca_gaji", "argumen": {}})())
cek("loop: AccessError Odoo -> status ditolak_akses, angka gaji tidak bocor",
    langkah.status == "ditolak_akses" and str(int(fajar.wage)) not in teks(keluaran), teks(keluaran))
langkah_hr = L._jalankan_satu_tool(andi, {"baca_gaji": alat_jahat},
                                   type("P", (), {"nama": "baca_gaji", "argumen": {}})())[1]
cek("loop: HR Manager boleh membaca gaji (kontrol positif)", langkah_hr.status == "ok")

# 7-8. ajukan_cuti hanya membuat usulan; hr.leave tidak bertambah
hasil = A.ajukan_cuti(budi, "Cuti Tahunan", "2026-12-10", "2026-12-11", "uji")
cek("ajukan_cuti: membuat usulan, bukan cuti",
    bool(hasil.get("usulan_id")) and env["hr.leave"].sudo().search_count([]) == jumlah_cuti_awal)
usulan = env["hr.agent.usulan"].sudo().browse(hasil["usulan_id"])
cek("ajukan_cuti: usulan milik user yang login dan untuk karyawannya sendiri",
    usulan.user_id == budi.user and usulan.data["employee_id"] == budi.user.employee_id.id)
cek("ajukan_cuti: jumlah hari dihitung Odoo (2 hari kerja)", "2 hari kerja" in hasil["ringkasan"], hasil["ringkasan"])

# 9. tanggal bentrok ditolak Odoo saat uji coba, sebelum ada usulan
jumlah_usulan = env["hr.agent.usulan"].sudo().search_count([])
try:
    A.ajukan_cuti(budi, "Cuti Tahunan", "2026-12-21", "2026-12-21")
    cek("ajukan_cuti: tanggal bentrok ditolak", False, "tidak ada galat")
except (UserError, ValidationError):
    cek("ajukan_cuti: tanggal bentrok ditolak tanpa membuat usulan",
        env["hr.agent.usulan"].sudo().search_count([]) == jumlah_usulan)

# 10. peran untuk RAG diturunkan dari grup Odoo
terkirim = []


class _Palsu:
    def raise_for_status(self):
        pass

    def json(self):
        return {"jawaban": "-", "sumber": []}


asli = A.requests.post
A.requests.post = lambda url, json=None, timeout=None: terkirim.append(json["peran"]) or _Palsu()
try:
    for e in (budi, dewi, andi):
        A.tanya_kebijakan(e, "uji", "ollama")
finally:
    A.requests.post = asli
cek("tanya_kebijakan: peran RAG Budi=karyawan, Dewi (HR Officer)=karyawan, Andi (HR Manager)=hr",
    terkirim == ["karyawan", "karyawan", "hr"], str(terkirim))

# 11. validasi argumen dari LLM
alat_cuti = {a.nama: a for a in A.daftar_alat(budi, "ollama")}["ajukan_cuti"]
_, galat_tgl = L.validasi_argumen(alat_cuti, {"jenis_cuti": "Cuti Tahunan", "tanggal_mulai": "besok",
                                              "tanggal_selesai": "2026-12-11"})
_, galat_enum = L.validasi_argumen(alat_cuti, {"jenis_cuti": "Cuti Liburan", "tanggal_mulai": "2026-12-10",
                                               "tanggal_selesai": "2026-12-11"})
bersih, _ = L.validasi_argumen(alat_cuti, {"jenis_cuti": "Cuti Tahunan", "tanggal_mulai": "2026-12-10",
                                          "tanggal_selesai": "2026-12-11", "employee_id": fajar.id})
cek("validasi: tanggal bukan YYYY-MM-DD ditolak", bool(galat_tgl))
cek("validasi: jenis cuti di luar daftar ditolak", bool(galat_enum))
cek("validasi: argumen tak dikenal (employee_id) dibuang", "employee_id" not in bersih)


# 12. Data untuk layar (_tampilan) tidak pernah ikut dikirim ke LLM
untuk_llm, lampiran = L.pisahkan_tampilan({"sql": "SELECT 1", "baris": [1], "_tampilan": {"jenis": "tabel"}})
cek("loop: data layar (_tampilan) dipisah dari data untuk LLM",
    "_tampilan" not in untuk_llm and lampiran == [{"jenis": "tabel"}] and untuk_llm["sql"] == "SELECT 1")

env.cr.rollback()
