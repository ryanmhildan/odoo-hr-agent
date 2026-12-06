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

# 9b. batalkan_cuti: membuat usulan, tidak menghapus cuti; tolak cuti disetujui & milik orang lain
hasil_batal = A.batalkan_cuti(budi, "2026-12-21")
cek("batalkan_cuti: membuat usulan, bukan menghapus cuti",
    bool(hasil_batal.get("usulan_id")) and env["hr.leave"].sudo().search_count([]) == jumlah_cuti_awal)
usulan_batal = env["hr.agent.usulan"].sudo().browse(hasil_batal["usulan_id"])
cek("batalkan_cuti: usulan milik user yang login dan untuk karyawannya sendiri",
    usulan_batal.jenis == "batalkan_cuti" and usulan_batal.user_id == budi.user
    and usulan_batal.data["employee_id"] == budi.user.employee_id.id)
cek("batalkan_cuti: ringkasan memuat jumlah hari kerja (3 hari kerja)",
    "3 hari kerja" in hasil_batal["ringkasan"], hasil_batal["ringkasan"])

jumlah_usulan = env["hr.agent.usulan"].sudo().search_count([])
try:
    A.batalkan_cuti(budi, "2026-08-20")
    cek("batalkan_cuti: cuti yang sudah disetujui ditolak", False, "tidak ada galat")
except UserError:
    cek("batalkan_cuti: cuti yang sudah disetujui ditolak tanpa membuat usulan",
        env["hr.agent.usulan"].sudo().search_count([]) == jumlah_usulan)

try:
    A.batalkan_cuti(budi, "2026-12-14")
    cek("batalkan_cuti: cuti milik karyawan lain ditolak", False, "tidak ada galat")
except UserError:
    cek("batalkan_cuti: cuti milik karyawan lain ditolak tanpa membuat usulan",
        env["hr.agent.usulan"].sudo().search_count([]) == jumlah_usulan)

# 10. RAG di dalam Odoo: dokumen rahasia gaji hanya untuk HR Manager (record rule, bukan parameter)
TANYA_GAJI = "Berapa rentang gaji pokok untuk level Manager?"


def dokumen_ditemukan(e):
    hasil = A.cari_kebijakan(e, TANYA_GAJI)
    return {p["sumber"].split("(")[-1].split(")")[0] for p in hasil.get("pasal", [])}


env.invalidate_all()
cek("cari_kebijakan (karyawan): dokumen gaji CONF-HR-010 tidak pernah dikembalikan",
    "CONF-HR-010" not in dokumen_ditemukan(budi), str(dokumen_ditemukan(budi)))
env.invalidate_all()
cek("cari_kebijakan (HR Officer): dokumen gaji juga tidak dikembalikan (aturan Odoo 19: gaji hanya HR Manager)",
    "CONF-HR-010" not in dokumen_ditemukan(dewi))
env.invalidate_all()
cek("cari_kebijakan (HR Manager): dokumen gaji dikembalikan (kontrol positif)", "CONF-HR-010" in dokumen_ditemukan(andi))
env.invalidate_all()
rahasia = env["hr.kebijakan.dokumen"].search([("nomor", "=", "CONF-HR-010")])
try:
    budi["hr.kebijakan.dokumen"].browse(rahasia.id).isi
    cek("ORM: karyawan membaca isi dokumen rahasia langsung ditolak", False)
except AccessError:
    cek("ORM: karyawan membaca isi dokumen rahasia langsung ditolak", True)
cek("ORM: potongan dokumen rahasia tidak terlihat oleh karyawan (record rule)",
    budi["hr.kebijakan.potongan"].search_count([("akses", "=", "hr")]) == 0)
try:
    budi["hr.kebijakan.dokumen"].browse(rahasia.id).write({"akses": "semua"})
    cek("ORM: karyawan tidak bisa mengubah label akses dokumen", False)
except AccessError:
    cek("ORM: karyawan tidak bisa mengubah label akses dokumen", True)
hasil = A.cari_kebijakan(budi, "Berapa harga saham perusahaan hari ini?")
cek("cari_kebijakan: pertanyaan di luar dokumen -> ditemukan=False (guardrail, LLM tidak diberi bahan)",
    hasil["ditemukan"] is False, str(hasil)[:150])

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

alat_batal = {a.nama: a for a in A.daftar_alat(budi, "ollama")}["batalkan_cuti"]
_, galat_tgl_batal = L.validasi_argumen(alat_batal, {"tanggal_mulai": "minggu depan"})
bersih_batal, _ = L.validasi_argumen(alat_batal, {"tanggal_mulai": "2026-12-21", "employee_id": fajar.id})
cek("validasi batalkan_cuti: tanggal bukan YYYY-MM-DD ditolak", bool(galat_tgl_batal))
cek("validasi batalkan_cuti: argumen tak dikenal (employee_id) dibuang", "employee_id" not in bersih_batal)


# 12. Data untuk layar (_tampilan) tidak pernah ikut dikirim ke LLM
untuk_llm, lampiran = L.pisahkan_tampilan({"sql": "SELECT 1", "baris": [1], "_tampilan": {"jenis": "tabel"}})
cek("loop: data layar (_tampilan) dipisah dari data untuk LLM",
    "_tampilan" not in untuk_llm and lampiran == [{"jenis": "tabel"}] and untuk_llm["sql"] == "SELECT 1")

# Penanda selesai: eval.uji_keamanan menganggap gagal jika baris ini tidak tercetak.
print("-- SELESAI --")
env.cr.rollback()
