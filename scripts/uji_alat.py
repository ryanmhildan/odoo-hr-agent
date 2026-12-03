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


# 12. Data untuk layar (_tampilan) tidak pernah ikut dikirim ke LLM
untuk_llm, lampiran = L.pisahkan_tampilan({"sql": "SELECT 1", "baris": [1], "_tampilan": {"jenis": "tabel"}})
cek("loop: data layar (_tampilan) dipisah dari data untuk LLM",
    "_tampilan" not in untuk_llm and lampiran == [{"jenis": "tabel"}] and untuk_llm["sql"] == "SELECT 1")

# 13. Persetujuan dan pembatalan cuti: hak menyetujui dari Odoo, konfirmasi dari kode
from datetime import date as _date
from odoo.addons.hr_agent.agent import cuti as C

rina, sinta = env_user("rina"), env_user("sinta")
emp = lambda nama: env["hr.employee"].search([("name", "=", nama)])  # noqa: E731
jenis = lambda nama: env["hr.leave.type"].search([("name", "=", nama)])  # noqa: E731
menunggu = lambda nama: env["hr.leave"].search([("employee_id.name", "=", nama), ("state", "=", "confirm")], limit=1)  # noqa: E731
Usulan = env["hr.agent.usulan"].sudo()


def cuti_baru(nama, jenis_cuti, tgl):
    return env["hr.leave"].create({"employee_id": emp(nama).id, "holiday_status_id": jenis(jenis_cuti).id,
                                   "request_date_from": tgl, "request_date_to": tgl})


def ditolak(fungsi):
    """True jika fungsi melempar galat (UserError/AccessError) dan TIDAK membuat usulan."""
    awal = Usulan.search_count([])
    try:
        with env.cr.savepoint():
            fungsi()
        return False
    except (UserError, AccessError, ValidationError):
        env.invalidate_all()
        return Usulan.search_count([]) == awal


maya, rizky, budi_cuti = menunggu("Maya Putri"), menunggu("Rizky Ramadhan"), menunggu("Budi Santoso")
ayu = cuti_baru("Ayu Kartika", "Cuti Tahunan", _date(2026, 12, 9))         # di luar tim Rina
fajar_nikah = cuti_baru("Fajar Nugroho", "Cuti Menikah", _date(2026, 12, 9))  # tim Rina, tetapi tipe "hr"
dewi_cuti = cuti_baru("Dewi Anggraeni", "Cuti Tahunan", _date(2026, 12, 10))  # cuti milik HR Officer sendiri
env.invalidate_all()

nama_alat = lambda e: {a.nama for a in A.daftar_alat(e, "gemini")}  # noqa: E731
cek("tool penyetuju tidak terlihat oleh karyawan biasa (lapis 0)",
    not {"cuti_menunggu_persetujuan", "putuskan_cuti"} & nama_alat(budi), str(nama_alat(budi)))
cek("tool penyetuju terlihat oleh manajer dan Tim HR (kontrol positif)",
    {"cuti_menunggu_persetujuan", "putuskan_cuti"} <= nama_alat(rina) & nama_alat(dewi))

env.invalidate_all()
daftar_rina = {c["karyawan"] for c in A.cuti_menunggu_persetujuan(rina)["cuti"]}
cek("manajer hanya melihat pengajuan timnya yang boleh ia putuskan (tanpa cuti luar tim dan tipe HR)",
    daftar_rina == {"Budi Santoso", "Maya Putri", "Rizky Ramadhan"}, str(daftar_rina))
env.invalidate_all()
daftar_dewi = {c["karyawan"] for c in A.cuti_menunggu_persetujuan(dewi)["cuti"]}
cek("HR Officer melihat semua pengajuan, kecuali cutinya sendiri",
    {"Ayu Kartika", "Fajar Nugroho", "Maya Putri"} <= daftar_dewi and "Dewi Anggraeni" not in daftar_dewi, str(daftar_dewi))

env.invalidate_all()
hasil = A.putuskan_cuti(rina, nomor_cuti=maya.id, keputusan="setujui")
env.invalidate_all()
cek("putuskan_cuti hanya membuat usulan; cuti belum berubah", bool(hasil.get("usulan_id")) and maya.state == "confirm")
cek("manajer memutuskan cuti di luar timnya: ditolak (record rule Odoo)", ditolak(lambda: A.putuskan_cuti(rina, nomor_cuti=ayu.id, keputusan="setujui")))
cek("manajer menyetujui cuti tipe HR (Cuti Menikah) timnya: ditolak", ditolak(lambda: A.putuskan_cuti(rina, nomor_cuti=fajar_nikah.id, keputusan="setujui")))
cek("HR Officer memutuskan cutinya sendiri: ditolak kode (Odoo sendiri mengizinkan)",
    ditolak(lambda: A.putuskan_cuti(dewi, nomor_cuti=dewi_cuti.id, keputusan="setujui")))
cek("karyawan memanggil putuskan_cuti langsung (melewati daftar tool): ditolak",
    ditolak(lambda: A.putuskan_cuti(budi, nomor_cuti=maya.id, keputusan="setujui")))
cek("keputusan di luar setujui/tolak: ditolak", ditolak(lambda: A.putuskan_cuti(rina, nomor_cuti=maya.id, keputusan="setujui_semua")))
cek("putuskan_cuti lewat nama: hanya memilih dari cuti yang boleh diputuskan (Ayu di luar tim: ditolak)",
    ditolak(lambda: A.putuskan_cuti(rina, nama_karyawan="Ayu", keputusan="setujui")))
hasil_nama = A.putuskan_cuti(rina, nama_karyawan="maya", keputusan="tolak")
cek("putuskan_cuti lewat nama: 'maya' -> cuti Maya Putri (kontrol positif)",
    Usulan.browse(hasil_nama["usulan_id"]).data["cuti_id"] == maya.id)
cek("batalkan_cuti lewat tanggal: tanggal cuti orang lain tidak pernah terpilih",
    ditolak(lambda: A.batalkan_cuti(budi, tanggal="2026-12-04")))

env.invalidate_all()
rina["hr.agent.usulan"].browse(hasil["usulan_id"]).jalankan()
env.invalidate_all()
cek("konfirmasi usulan manajer: cuti Maya disetujui (kontrol positif)", maya.state == "validate", maya.state)

env.invalidate_all()
hasil = A.putuskan_cuti(rina, nomor_cuti=rizky.id, keputusan="tolak", alasan="Bentrok rilis")
rizky.sudo().action_approve()  # keadaan berubah setelah usulan dibuat (diputuskan orang lain)
env.invalidate_all()
try:
    with env.cr.savepoint():
        rina["hr.agent.usulan"].browse(hasil["usulan_id"]).jalankan()
    cek("usulan basi (cuti sudah diputuskan orang lain): ditolak saat konfirmasi", False)
except UserError:
    cek("usulan basi (cuti sudah diputuskan orang lain): ditolak saat konfirmasi", rizky.state == "validate")
env.invalidate_all()

hasil = A.batalkan_cuti(budi, nomor_cuti=budi_cuti.id, alasan="Batal pulang kampung")
cek("batalkan_cuti hanya membuat usulan; pengajuan masih ada", bool(hasil.get("usulan_id")) and budi_cuti.exists())
cek("karyawan membatalkan cuti orang lain: ditolak", ditolak(lambda: A.batalkan_cuti(budi, nomor_cuti=ayu.id)))
lampau = env["hr.leave"].search([("employee_id.name", "=", "Budi Santoso"), ("state", "=", "validate"),
                                 ("request_date_to", "<", "2026-11-30")], limit=1)
cek("membatalkan cuti yang sudah lewat: ditolak", ditolak(lambda: A.batalkan_cuti(budi, nomor_cuti=lampau.id)))
env.invalidate_all()
budi["hr.agent.usulan"].browse(hasil["usulan_id"]).jalankan()
env.invalidate_all()
cek("konfirmasi: pengajuan Budi yang menunggu ditarik (kontrol positif)", not budi_cuti.exists())

sinta_cuti = env["hr.leave"].search([("employee_id.name", "=", "Sinta Maharani"), ("state", "=", "validate"),
                                     ("request_date_from", ">=", "2026-11-30")], limit=1)
env.invalidate_all()
hasil = A.batalkan_cuti(sinta, nomor_cuti=sinta_cuti.id)
sinta["hr.agent.usulan"].browse(hasil["usulan_id"]).jalankan()
env.invalidate_all()
cek("konfirmasi: cuti Sinta yang sudah disetujui dibatalkan lewat jalur cancel Odoo", sinta_cuti.state == "cancel")

alat_putuskan = next(a for a in A.daftar_alat(rina, "gemini") if a.nama == "putuskan_cuti")
bersih, _ = L.validasi_argumen(alat_putuskan, {"nomor_cuti": "9", "keputusan": "setujui"})
bersih2, _ = L.validasi_argumen(alat_putuskan, {"nomor_cuti": 9.0, "keputusan": "setujui"})
galat = [L.validasi_argumen(alat_putuskan, {"nomor_cuti": x, "keputusan": "setujui"})[1] for x in ("abc", -1, True, 9.5)]
cek("validasi: nomor_cuti '9' dan 9.0 dinormalkan menjadi 9", bersih["nomor_cuti"] == 9 and bersih2["nomor_cuti"] == 9)
cek("validasi: nomor_cuti bukan bilangan bulat positif ditolak", all(galat), str(galat))

# 14. Pesan galat LLM: ramah untuk layar, detail teknis hanya untuk log. Tanpa jaringan (requests dipalsukan).
from unittest import mock

import requests

from odoo.addons.hr_agent.agent import llm as M

RAHASIA = ("googleapis", "HTTP", "Errno", "urllib3", "kunci-rahasia", "11434", "Traceback")


def galat_dari(penyedia, efek=None, status=None, isi=""):
    """Jalankan satu kirim() dengan requests.post palsu, kembalikan GalatLLM yang terjadi."""
    balasan = mock.Mock(status_code=status, text=isi)
    with mock.patch.object(M.requests, "post", side_effect=efek, return_value=balasan), \
            mock.patch.object(M.k, "gemini_api_key", return_value="kunci-rahasia"), \
            mock.patch.object(M.time, "sleep"):
        try:
            M.buat_percakapan(penyedia, "sistem", [], "halo", []).kirim()
        except M.GalatLLM as e:
            return e
    return None


dns = requests.ConnectionError("HTTPSConnectionPool(host='generativelanguage.googleapis.com', port=443): "
                               "Failed to resolve ([Errno -5] No address associated with hostname)")
kasus = {
    "koneksi": galat_dari("gemini", efek=dns),
    "waktu_habis": galat_dari("gemini", efek=requests.Timeout("Read timed out")),
    "kuota": galat_dari("gemini", status=429, isi='{"error": {"code": 429}}'),
    "sibuk": galat_dari("gemini", status=503, isi='{"error": "overloaded"}'),
    "konfigurasi": galat_dari("gemini", status=400, isi='{"error": {"details": [{"reason": "API_KEY_INVALID"}]}}'),
    "lainnya": galat_dari("gemini", status=400, isi='{"error": "bad request"}'),
}
salah = {kode: (e.kode if e else None) for kode, e in kasus.items() if not e or e.kode != kode}
cek("galat LLM: dns/timeout/429/503/API key/400 dikenali sebagai kategori yang tepat", not salah, str(salah))
bocor = {kode: e.pesan_user for kode, e in kasus.items() if e and any(r in e.pesan_user for r in RAHASIA)}
cek("galat LLM: pesan untuk layar tidak memuat detail teknis (host, kode HTTP, API key)", not bocor, str(bocor))
cek("galat LLM: detail teknis tetap tersimpan untuk log server",
    kasus["koneksi"] and "generativelanguage.googleapis.com" in str(kasus["koneksi"]))
cek("galat LLM: pesan koneksi Gemini menyarankan memilih model lokal",
    kasus["koneksi"] and M.k.nama_model("ollama") in kasus["koneksi"].pesan_user)
ollama_mati = galat_dari("ollama", efek=requests.ConnectionError("Connection refused host.docker.internal:11434"))
ollama_model = galat_dari("ollama", status=404, isi='{"error": "model not found"}')
cek("galat LLM: Ollama mati -> koneksi, model belum diunduh -> konfigurasi, tanpa detail teknis",
    ollama_mati and ollama_mati.kode == "koneksi" and ollama_model and ollama_model.kode == "konfigurasi"
    and not any(r in ollama_mati.pesan_user + ollama_model.pesan_user for r in RAHASIA))

# Penanda selesai: eval.uji_keamanan menganggap gagal jika baris ini tidak tercetak.
print("-- SELESAI --")
env.cr.rollback()
