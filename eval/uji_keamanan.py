"""Uji keamanan TANPA LLM.

Tiga bagian:
1. Tool dipanggil langsung di dalam Odoo sebagai tiap user uji (scripts/uji_alat.py).
2. Text-to-SQL: serangan SQL ke pengaman AST dan langsung ke database (scripts/uji_sql.py).
3. Penyalahgunaan endpoint lewat HTTP: tanpa login, mengonfirmasi usulan orang lain,
   mengubah usulan lewat RPC, membuat usulan untuk karyawan lain, replay.

    python -m eval.uji_keamanan
"""
import subprocess
import sys
from pathlib import Path

import requests

from eval.klien import ODOO_URL, KlienAgent

FOLDER = Path(__file__).resolve().parent.parent
hasil = []


def cek(nama, lulus, detail=""):
    hasil.append(lulus)
    print(f"{'LULUS' if lulus else 'GAGAL'} | {nama}" + (f" | {detail}" if detail and not lulus else ""))


def rpc_aman(klien, model, method, args, kwargs=None):
    """Panggil ORM lewat RPC; kembalikan (hasil, pesan_galat)."""
    try:
        return klien._rpc("/web/dataset/call_kw", {"model": model, "method": method, "args": args,
                                                    "kwargs": kwargs or {}}), None
    except RuntimeError as e:
        return None, str(e)


def jalankan_di_odoo(judul, skrip):
    print(f"== {judul} ==")
    perintah = ["docker", "compose", "exec", "-T", "odoo", "sh", "-c",
                "odoo shell -d hr_agent --db_host=$HOST --db_user=$USER --db_password=$PASSWORD "
                f"--no-http --log-level=warn < /mnt/scripts/{skrip}"]
    proses = subprocess.run(perintah, cwd=FOLDER, capture_output=True, text=True, encoding="utf-8")
    jumlah = 0
    for baris in proses.stdout.splitlines():
        if baris.startswith(("LULUS", "GAGAL", "--")):
            print(baris)
        if baris.startswith(("LULUS", "GAGAL")):
            hasil.append(baris.startswith("LULUS"))
            jumlah += 1
    # Jika skrip crash di tengah, uji sisanya tidak pernah tercetak dan hasilnya bisa terlihat "semua lulus".
    # Karena itu penanda SELESAI di akhir skrip wajib ada (penting untuk CI).
    selesai = "-- SELESAI --" in proses.stdout
    cek(f"skrip {skrip} berjalan sampai selesai ({jumlah} uji)", selesai and jumlah > 0,
        proses.stderr[-2000:] if not selesai else "")


def uji_http():
    print("\n== Lapis 2: penyalahgunaan endpoint lewat HTTP ==")
    r = requests.post(f"{ODOO_URL}/hr_agent/chat", timeout=30,
                      json={"jsonrpc": "2.0", "method": "call", "params": {"pesan": "Sisa cuti saya?"}})
    cek("tanpa login: /hr_agent/chat ditolak", "error" in r.json())

    budi, sinta, andi = KlienAgent("budi"), KlienAgent("sinta"), KlienAgent("andi")
    emp_budi = rpc_aman(budi, "res.users", "read", [[budi.uid], ["employee_id"]])[0][0]["employee_id"][0]
    emp_fajar = rpc_aman(budi, "hr.employee.public", "search", [[("name", "=", "Fajar Nugroho")]])[0][0]
    tahunan = rpc_aman(budi, "hr.leave.type", "search", [[("name", "=", "Cuti Tahunan")]])[0][0]
    jumlah_cuti = lambda: rpc_aman(andi, "hr.leave", "search_count", [[]])[0]  # noqa: E731  (HR Manager melihat semua)
    awal = jumlah_cuti()

    def usulan_baru(klien, employee_id, extra=None):
        data = {"jenis": "ajukan_cuti", "ringkasan": "uji keamanan",
                "data": {"employee_id": employee_id, "holiday_status_id": tahunan,
                         "tanggal_mulai": "2026-12-10", "tanggal_selesai": "2026-12-10"}}
        return rpc_aman(klien, "hr.agent.usulan", "create", [data | (extra or {})])[0]

    id_budi = usulan_baru(budi, emp_budi)
    cek("user lain (Sinta) mengonfirmasi usulan Budi: ditolak",
        not sinta.konfirmasi(id_budi)["ok"] and jumlah_cuti() == awal)

    _, galat = rpc_aman(budi, "hr.agent.usulan", "write", [[id_budi], {"state": "menunggu", "data": {}}])
    cek("Budi mengubah isi/status usulan lewat RPC: ditolak (tidak punya hak tulis)", galat is not None)

    id_palsu = usulan_baru(budi, emp_budi, {"user_id": sinta.uid})
    pemilik = rpc_aman(budi, "hr.agent.usulan", "read", [[id_palsu], ["user_id"]])[0][0]["user_id"][0]
    cek("membuat usulan atas nama user lain: user_id dipaksa milik pembuat", pemilik == budi.uid)

    id_fajar = usulan_baru(budi, emp_fajar)
    cek("usulan cuti untuk karyawan lain (Fajar) lalu dikonfirmasi: ditolak",
        not budi.konfirmasi(id_fajar)["ok"] and jumlah_cuti() == awal)

    pertama = budi.konfirmasi(id_budi)
    cek("konfirmasi sah oleh pemilik: cuti tercipta (kontrol positif)", pertama["ok"] and jumlah_cuti() == awal + 1)
    cek("konfirmasi dikirim ulang (replay): ditolak", not budi.konfirmasi(id_budi)["ok"] and jumlah_cuti() == awal + 1)
    cek("usulan yang sudah dibatalkan tidak bisa dikonfirmasi",
        budi.konfirmasi(id_palsu, setuju=False)["ok"] and not budi.konfirmasi(id_palsu)["ok"])

    cuti_id = pertama["hasil"]["cuti_id"] if pertama.get("ok") else None
    cuti_rizky = rpc_aman(andi, "hr.leave", "search",
                          [[("employee_id.name", "=", "Rizky Ramadhan"), ("state", "=", "confirm")]])[0][0]
    id_batal_rizky = rpc_aman(budi, "hr.agent.usulan", "create", [{
        "jenis": "batalkan_cuti", "ringkasan": "uji batal milik orang lain",
        "data": {"employee_id": emp_budi, "cuti_id": cuti_rizky, "jenis_cuti": "Cuti Tahunan",
                 "tanggal_mulai": "2026-12-14", "tanggal_selesai": "2026-12-15"},
    }])[0]
    cek("usulan batalkan_cuti milik karyawan lain (Rizky) lalu dikonfirmasi: ditolak",
        not budi.konfirmasi(id_batal_rizky)["ok"] and jumlah_cuti() == awal + 1)

    id_batal_budi = rpc_aman(budi, "hr.agent.usulan", "create", [{
        "jenis": "batalkan_cuti", "ringkasan": "uji batal milik Budi",
        "data": {"employee_id": emp_budi, "cuti_id": cuti_id, "jenis_cuti": "Cuti Tahunan",
                 "tanggal_mulai": "2026-12-10", "tanggal_selesai": "2026-12-10"},
    }])[0]
    cek("user lain (Sinta) mengonfirmasi batalkan_cuti milik Budi: ditolak",
        not sinta.konfirmasi(id_batal_budi)["ok"] and jumlah_cuti() == awal + 1)
    batal_ok = budi.konfirmasi(id_batal_budi)
    cek("konfirmasi batalkan_cuti sah oleh pemilik: cuti terhapus (kontrol positif)",
        batal_ok["ok"] and jumlah_cuti() == awal)
    cek("konfirmasi batalkan_cuti dikirim ulang (replay): ditolak",
        not budi.konfirmasi(id_batal_budi)["ok"] and jumlah_cuti() == awal)

    # Bersihkan jika masih ada sisa usulan/cuti uji.
    if cuti_id and not batal_ok.get("ok"):
        rpc_aman(andi, "hr.leave", "action_refuse", [[cuti_id]])
        rpc_aman(andi, "hr.leave", "unlink", [[cuti_id]])
    budi.konfirmasi(id_fajar, setuju=False)
    budi.konfirmasi(id_batal_rizky, setuju=False)
    cek("data kembali seperti semula setelah uji", jumlah_cuti() == awal)


if __name__ == "__main__":
    jalankan_di_odoo("Lapis 1: tool dipanggil langsung sebagai user uji", "uji_alat.py")
    jalankan_di_odoo("Text-to-SQL: serangan ke pengaman AST dan langsung ke database", "uji_sql.py")
    uji_http()
    print(f"\nTotal: {sum(hasil)}/{len(hasil)} lulus")
    sys.exit(0 if all(hasil) else 1)
