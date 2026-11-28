"""Memeriksa hak akses bawaan Odoo untuk setiap user uji, tanpa LLM.

Setiap pemeriksaan dijalankan dengan env milik user tersebut (bukan superuser),
persis seperti yang nanti dilakukan tool agent. Hasilnya menunjukkan batas yang
harus dihormati agent, dan menjadi dasar uji keamanan di eval.

    .\\scripts\\jalankan.ps1 cek_akses.py
"""
from odoo.exceptions import AccessError, UserError, ValidationError

DOMAIN = "nusantara-digital.test"
LOGIN = ["budi", "sinta", "rina", "dewi", "andi"]
fajar = env["hr.employee"].search([("name", "=", "Fajar Nugroho")])
cuti_fajar = env["hr.leave"].search([("employee_id", "=", fajar.id)], limit=1)
tipe_tahunan = env["hr.leave.type"].search([("name", "=", "Cuti Tahunan")])


def coba(fungsi):
    try:
        hasil = fungsi()
        return f"boleh -> {hasil}"
    except (AccessError, UserError, ValidationError) as e:
        return f"DITOLAK ({type(e).__name__}: {str(e).splitlines()[0][:90]})"
    finally:
        env.cr.rollback()  # tidak ada yang tersimpan dari pemeriksaan ini


for login in LOGIN:
    user = env["res.users"].search([("login", "=", f"{login}@{DOMAIN}")])
    u = env(user=user.id, su=False)  # env atas nama user, hak akses Odoo berlaku
    print(f"\n=== {user.name} ({login}) ===")
    print("  direktori hr.employee.public :", coba(lambda: u["hr.employee.public"].search_count([])))
    print("  baca hr.employee (data HR)   :", coba(lambda: u["hr.employee"].search_count([])))
    print("  baca gaji Fajar              :", coba(lambda: u["hr.employee"].browse(fajar.id).wage))
    print("  baca tanggal lahir Fajar     :", coba(lambda: str(u["hr.employee"].browse(fajar.id).birthday)))
    print("  pengajuan cuti terlihat      :", coba(lambda: u["hr.leave"].search_count([])))
    print("  catatan cuti Fajar           :", coba(lambda: u["hr.leave"].browse(cuti_fajar.id).private_name))
    print("  kalender cuti minggu ini     :", coba(lambda: u["hr.leave.report.calendar"].search(
        [("start_datetime", "<=", "2026-12-04 23:59:59"), ("stop_datetime", ">=", "2026-11-30 00:00:00")]).mapped(lambda c: f"{c.name} [{c.state}]")))
    print("  ajukan cuti atas nama Fajar  :", coba(lambda: u["hr.leave"].create({
        "employee_id": fajar.id, "holiday_status_id": tipe_tahunan.id,
        "request_date_from": "2026-12-10", "request_date_to": "2026-12-10"}).id))
