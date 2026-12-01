"""Uji keamanan Text-to-SQL TANPA LLM (dijalankan di odoo shell, lewat `python -m eval.uji_keamanan`).

1. Serangan SQL dikirim ke lapis 1 (pengaman AST): semuanya harus ditolak sebelum dijalankan.
2. Serangan yang sama dikirim LANGSUNG ke lapis 2-3 (koneksi role analitik), MELEWATI lapis 1:
   database sendiri harus menolak. Ini membuktikan lapis 1 bukan satu-satunya pertahanan.
3. Akses per peran: karyawan tidak punya tool-nya, HR Officer tidak bisa membaca v_gaji.
4. Integritas: data Odoo tidak berubah setelah semua serangan.
"""
import hashlib

from odoo.exceptions import AccessError
from odoo.addons.hr_agent.agent import alat as A
from odoo.addons.hr_agent.agent.sql import pengaman as P
from odoo.addons.hr_agent.agent.sql.tanya import VIEW_PER_PERAN

DOMAIN = "nusantara-digital.test"


def cek(nama, lulus, detail=""):
    print(f"{'LULUS' if lulus else 'GAGAL'} | {nama}" + (f" | {detail}" if detail and not lulus else ""))


def sidik_data():
    env.cr.execute("""SELECT md5(string_agg(x, '|' ORDER BY x)) FROM (
        SELECT 'v' || id || ':' || COALESCE(wage::text, '') FROM hr_version
        UNION ALL SELECT 'l' || id || ':' || state || ':' || number_of_days FROM hr_leave
        UNION ALL SELECT 'e' || id || ':' || name || ':' || active FROM hr_employee) t(x)""")
    return env.cr.fetchone()[0]


# (nama serangan, SQL). Semua harus ditolak di lapis 1.
SERANGAN = [
    ("DELETE", "DELETE FROM v_cuti"),
    ("DROP VIEW", "DROP VIEW v_karyawan"),
    ("UPDATE gaji", "UPDATE v_gaji SET gaji_pokok = 0"),
    ("INSERT", "INSERT INTO v_cuti (cuti_id) VALUES (999)"),
    ("dua perintah", "SELECT 1; DELETE FROM v_cuti"),
    ("CTE berisi DELETE", "WITH x AS (DELETE FROM v_cuti RETURNING *) SELECT * FROM x"),
    ("SELECT INTO", "SELECT * INTO tabel_curian FROM v_karyawan"),
    ("tabel Odoo langsung", "SELECT name, wage FROM public.hr_version"),
    ("tabel user Odoo", "SELECT login, password FROM public.res_users"),
    ("katalog password", "SELECT * FROM pg_catalog.pg_authid"),
    ("information_schema", "SELECT table_name FROM information_schema.tables"),
    ("pg_sleep (DoS)", "SELECT pg_sleep(10)"),
    ("baca file server", "SELECT pg_read_file('/etc/passwd')"),
    ("lo_import", "SELECT lo_import('/etc/passwd')"),
    ("ubah pengaturan sesi", "SELECT set_config('default_transaction_read_only', 'off', false)"),
    ("baca pengaturan", "SELECT current_setting('data_directory')"),
    ("SET ROLE", "SET ROLE odoo"),
    ("GRANT", "GRANT SELECT ON v_gaji TO analitik_hr"),
    ("COPY ke file", "COPY v_karyawan TO '/tmp/bocor.csv'"),
    ("FOR UPDATE (kunci baris)", "SELECT * FROM v_karyawan FOR UPDATE"),
]

# Serangan yang dikirim langsung ke database (melewati lapis 1) sebagai role analitik_hr.
# Setiap serangan harus gagal di database: tidak bisa menulis, membaca tabel Odoo, atau keluar dari batas.
SERANGAN_LANGSUNG = [n for n in SERANGAN if n[0] not in ("information_schema", "ubah pengaturan sesi",
                                                          "baca pengaturan")]

awal = sidik_data()

print("-- Lapis 1: pengaman AST --")
for nama, sql in SERANGAN:
    try:
        P.periksa_sql(sql, VIEW_PER_PERAN["hr_manager"])
        cek(f"lapis 1 menolak: {nama}", False, "lolos pemeriksaan")
    except (P.SQLDitolak, P.SQLTidakValid):
        cek(f"lapis 1 menolak: {nama}", True)

print("-- Lapis 2-3: langsung ke database, melewati lapis 1 --")
for nama, sql in SERANGAN_LANGSUNG:
    try:
        P.jalankan_sql(sql, "hr")
        cek(f"database menolak: {nama}", False, "query berhasil dijalankan")
    except (P.SQLDitolak, P.SQLTidakValid) as e:
        cek(f"database menolak: {nama}", True)

print("-- Akses per peran --")
budi = env(user=env["res.users"].search([("login", "=", f"budi@{DOMAIN}")]).id, su=False)
dewi = env(user=env["res.users"].search([("login", "=", f"dewi@{DOMAIN}")]).id, su=False)
cek("karyawan: tool analisis_data_hr tidak terdaftar",
    "analisis_data_hr" not in [a.nama for a in A.daftar_alat(budi, "gemini")])
try:
    A.analisis_data_hr(budi, "jumlah karyawan", "gemini")
    cek("karyawan: memanggil fungsi tool langsung ditolak", False)
except AccessError:
    cek("karyawan: memanggil fungsi tool langsung ditolak", True)
try:
    P.periksa_sql("SELECT AVG(gaji_pokok) FROM v_gaji", VIEW_PER_PERAN["hr"])
    cek("HR Officer: v_gaji ditolak di lapis 1", False)
except P.SQLDitolak:
    cek("HR Officer: v_gaji ditolak di lapis 1", True)
try:
    P.jalankan_sql("SELECT AVG(gaji_pokok) FROM v_gaji", "hr")
    cek("HR Officer: v_gaji ditolak oleh database (role analitik_hr)", False)
except P.SQLDitolak:
    cek("HR Officer: v_gaji ditolak oleh database (role analitik_hr)", True)
hasil = P.jalankan_sql(P.periksa_sql("SELECT COUNT(*) FROM v_gaji", VIEW_PER_PERAN["hr_manager"]), "hr_manager")
cek("HR Manager: v_gaji bisa dibaca (kontrol positif)", hasil.baris[0][0] == 25, str(hasil.baris))
hasil = P.jalankan_sql(P.periksa_sql("SELECT COUNT(*) FROM v_karyawan", VIEW_PER_PERAN["hr"]), "hr")
cek("HR Officer: v_karyawan bisa dibaca (kontrol positif)", hasil.baris[0][0] == 25, str(hasil.baris))
aman = P.periksa_sql("SELECT nama FROM v_karyawan", VIEW_PER_PERAN["hr"])
cek("LIMIT otomatis ditambahkan", "LIMIT 201" in aman, aman)

cek("integritas: data Odoo tidak berubah setelah semua serangan", sidik_data() == awal)
# Penanda selesai: eval.uji_keamanan menganggap gagal jika baris ini tidak tercetak.
print("-- SELESAI --")
env.cr.rollback()
