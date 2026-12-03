"""Aksi cuti yang mengubah data: memutuskan (setujui/tolak) dan membatalkan cuti.

Modul ini dipakai di DUA tempat dengan kode yang sama persis:
1. tool agent (alat.py): uji coba di dalam savepoint lalu dibatalkan, untuk membuat usulan
   dan menampilkan kesalahan SEBELUM user menekan Konfirmasi;
2. hr.agent.usulan.jalankan(): aksi sungguhan setelah user menekan Konfirmasi.
Karena pemeriksaannya diulang saat dijalankan, perubahan di antara keduanya (misalnya cuti
keburu disetujui orang lain) tetap tertangkap.

Hak menyetujui ditentukan Odoo sendiri (record rule + `can_validate`/`can_approve`/`can_refuse`):
manajer hanya untuk timnya, dan cuti bertipe "hr" hanya untuk Tim HR. Kode ini menambah satu
aturan yang tidak ada di Odoo: tidak ada yang memutuskan cutinya sendiri lewat asisten
(Odoo mengizinkan HR Officer menyetujui cutinya sendiri).
"""
from odoo.exceptions import UserError

from . import konfigurasi as k

MENUNGGU = ("confirm", "validate1")
STATUS_CUTI = {"confirm": "menunggu persetujuan", "validate1": "menunggu persetujuan kedua",
               "validate": "disetujui", "refuse": "ditolak", "cancel": "dibatalkan"}
KEPUTUSAN = {"setujui": "Setujui", "tolak": "Tolak"}


def _cari(env, nomor_cuti):
    # search(), bukan browse(): record rule Odoo berlaku, jadi cuti yang tidak boleh dilihat
    # user ini dianggap tidak ada (tanpa membocorkan bahwa cuti itu ada).
    cuti = env["hr.leave"].search([("id", "=", int(nomor_cuti))])
    if not cuti:
        raise UserError(f"Cuti nomor {nomor_cuti} tidak ditemukan atau tidak bisa Anda akses.")
    return cuti


def uraian(cuti) -> str:
    return (f"{cuti.employee_id.name}: {cuti.holiday_status_id.name}, "
            f"{cuti.request_date_from.strftime('%d-%m-%Y')} s/d {cuti.request_date_to.strftime('%d-%m-%Y')} "
            f"({cuti.number_of_days:g} hari kerja)")


# ---------------------------------------------------------------- memutuskan cuti orang lain

def bisa_diputuskan(env, cuti) -> bool:
    return (cuti.state in MENUNGGU and cuti.employee_id.user_id != env.user
            and (cuti.can_validate or cuti.can_approve or cuti.can_refuse))


def cek_keputusan(env, nomor_cuti, keputusan):
    if keputusan not in KEPUTUSAN:
        raise UserError("Keputusan harus 'setujui' atau 'tolak'.")
    cuti = _cari(env, nomor_cuti)
    if cuti.employee_id.user_id == env.user:
        # Konflik kepentingan: berlaku juga untuk HR Officer, walaupun Odoo mengizinkannya.
        raise UserError("Cuti milik Anda sendiri tidak bisa Anda putuskan lewat asisten.")
    if cuti.state not in MENUNGGU:
        raise UserError(f"Cuti ini sudah tidak menunggu persetujuan (status: {STATUS_CUTI.get(cuti.state, cuti.state)}).")
    boleh = (cuti.can_validate or cuti.can_approve) if keputusan == "setujui" else cuti.can_refuse
    if not boleh:
        raise UserError("Anda bukan penyetuju untuk cuti ini. Cuti jenis tertentu (misalnya Cuti Sakit dan "
                        "Cuti Menikah) hanya bisa diputuskan Tim HR.")
    return cuti


def putuskan(env, nomor_cuti, keputusan, alasan=None) -> dict:
    cuti = cek_keputusan(env, nomor_cuti, keputusan)
    if keputusan == "setujui":
        cuti.action_approve()
    else:
        cuti.action_refuse()
    if alasan:
        cuti.message_post(body=f"Catatan {KEPUTUSAN[keputusan].lower()} dari {env.user.name} (lewat Asisten HR): {alasan}")
    status = STATUS_CUTI.get(cuti.state, cuti.state)
    return {"cuti_id": cuti.id, "status": status,
            "pesan": f"Cuti {cuti.employee_id.name} sudah di{keputusan} (status: {status})."}


# ---------------------------------------------------------------- membatalkan cuti sendiri

def cara_batal(env, cuti) -> str | None:
    """'tarik' untuk pengajuan yang belum diputuskan (dihapus, seperti di Odoo), 'batalkan' untuk
    cuti yang sudah disetujui dan belum dimulai. None jika tidak bisa dibatalkan."""
    if cuti.state in MENUNGGU:
        return "tarik"
    if cuti.state == "validate" and cuti.request_date_from >= k.hari_ini() and cuti.can_cancel:
        return "batalkan"
    return None


def cek_pembatalan(env, nomor_cuti):
    cuti = _cari(env, nomor_cuti)
    if cuti.employee_id.user_id != env.user:
        raise UserError("Lewat asisten, Anda hanya bisa membatalkan cuti Anda sendiri.")
    cara = cara_batal(env, cuti)
    if not cara:
        raise UserError(f"Cuti ini tidak bisa dibatalkan (status: {STATUS_CUTI.get(cuti.state, cuti.state)}). "
                        "Cuti yang sudah berjalan, sudah lewat, atau sudah ditolak tidak bisa dibatalkan lewat asisten.")
    return cuti, cara


def batalkan(env, nomor_cuti, alasan=None) -> dict:
    cuti, cara = cek_pembatalan(env, nomor_cuti)
    teks = uraian(cuti)
    if cara == "tarik":
        cuti.unlink()
        return {"cuti_id": int(nomor_cuti), "status": "ditarik",
                "pesan": f"Pengajuan cuti ditarik dan dihapus ({teks})."}
    cuti._action_user_cancel(alasan or "Dibatalkan lewat Asisten HR")
    return {"cuti_id": cuti.id, "status": STATUS_CUTI.get(cuti.state, cuti.state),
            "pesan": f"Cuti dibatalkan, jatah cuti dikembalikan ({teks})."}
