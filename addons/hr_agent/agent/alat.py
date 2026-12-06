"""Tool yang bisa dipanggil agent.

Aturan yang berlaku untuk SEMUA tool:
1. `env` yang diterima adalah env milik user yang login (request.env), tidak pernah
   `sudo()`. Grup dan record rules Odoo berlaku. Kalau user tidak berhak, Odoo
   melempar AccessError dan loop agent meneruskannya ke LLM sebagai penolakan.
2. Tool baca langsung jalan. Tool tulis (ajukan_cuti) TIDAK mengubah data. Tool itu
   hanya membuat usulan yang harus dikonfirmasi user lewat tombol di layar.
3. Yang dikembalikan hanya field yang memang dibutuhkan untuk menjawab, bukan seluruh record.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Callable

from odoo.exceptions import AccessError, UserError

from . import konfigurasi as k
from .rag.cari import cari as cari_potongan
from .sql.tanya import jawab_dengan_sql

STATUS_CUTI = {"confirm": "menunggu persetujuan", "validate1": "menunggu persetujuan kedua",
               "validate": "disetujui"}


@dataclass
class Alat:
    nama: str
    deskripsi: str
    parameter: dict          # JSON Schema (subset yang didukung Ollama dan Gemini)
    fungsi: Callable
    mengubah_data: bool = False
    bidang_tanggal: tuple = ()  # parameter berformat YYYY-MM-DD, dicek oleh validator di loop

    def skema(self) -> dict:
        return {"name": self.nama, "description": self.deskripsi, "parameters": self.parameter}


def _objek(properti: dict | None = None, wajib: list | None = None) -> dict:
    return {"type": "object", "properties": properti or {}, "required": wajib or []}


def _karyawan_saya(env):
    karyawan = env.user.employee_id
    if not karyawan:
        raise UserError("Akun Anda belum terhubung dengan data karyawan di Odoo.")
    return karyawan


def _tgl(dt: datetime) -> str:
    """Datetime UTC dari Odoo -> tanggal di zona waktu Jakarta."""
    return (dt + timedelta(hours=7)).date().isoformat()


# ---------------------------------------------------------------- tool baca

def profil_saya(env):
    emp = _karyawan_saya(env)
    return {
        "nama": emp.name,
        "jabatan": emp.job_title or emp.job_id.name,
        "departemen": emp.department_id.name,
        "atasan_langsung": emp.parent_id.name,
        "penyetuju_cuti": emp.leave_manager_id.name or "Tim HR",
        "email_kerja": emp.work_email,
    }


def sisa_cuti(env):
    emp = _karyawan_saya(env)
    jenis_berjatah = env["hr.leave.type"].with_context(employee_id=emp.id).search([("requires_allocation", "=", True)])
    saldo, kalimat = [], []
    for jenis in jenis_berjatah:
        sisa = jenis.max_leaves - jenis.leaves_taken
        menunggu = round(sisa - jenis.virtual_remaining_leaves, 2)
        # Kalimat fakta dirangkai kode, karena model kecil sering keliru memilih
        # angka "sisa" yang mana (sisa resmi vs sisa jika pengajuan disetujui).
        teks = f"{jenis.name}: jatah {jenis.max_leaves:g} hari, sudah diambil {jenis.leaves_taken:g}, sisa {sisa:g} hari"
        if menunggu:
            teks += (f"; {menunggu:g} hari sedang menunggu persetujuan, jadi sisa menjadi "
                     f"{jenis.virtual_remaining_leaves:g} hari jika pengajuan itu disetujui")
        kalimat.append(teks + ".")
        saldo.append({
            "jenis_cuti": jenis.name,
            "jatah": jenis.max_leaves,
            "sudah_diambil": jenis.leaves_taken,
            "sisa": sisa,
            "sedang_menunggu_persetujuan": menunggu,
            "sisa_jika_pengajuan_disetujui": jenis.virtual_remaining_leaves,
        })
    tanpa_jatah = env["hr.leave.type"].search([("requires_allocation", "=", False)]).mapped("name")
    pengajuan = env["hr.leave"].search([
        ("employee_id", "=", emp.id), ("state", "in", list(STATUS_CUTI)),
        ("request_date_to", ">=", k.hari_ini()),
    ], order="request_date_from")
    return {
        "ringkasan": " ".join(kalimat) or "Belum punya jatah cuti berjatah tahun ini.",
        "saldo_cuti_berjatah": saldo,
        "jenis_cuti_tanpa_jatah": tanpa_jatah,
        "pengajuan_mendatang": [{
            "jenis_cuti": c.holiday_status_id.name, "mulai": str(c.request_date_from),
            "selesai": str(c.request_date_to), "jumlah_hari": c.number_of_days,
            "status": STATUS_CUTI.get(c.state, c.state),
        } for c in pengajuan],
    }


def daftar_cuti(env, tanggal_mulai, tanggal_selesai, departemen=None):
    mulai, selesai = date.fromisoformat(tanggal_mulai), date.fromisoformat(tanggal_selesai)
    if selesai < mulai:
        raise UserError("tanggal_selesai tidak boleh sebelum tanggal_mulai.")
    if (selesai - mulai).days > 62:
        raise UserError("Rentang tanggal maksimal 2 bulan.")
    # Kalender cuti Odoo. Untuk karyawan biasa, Odoo sendiri menyembunyikan JENIS cuti
    # orang lain (privasi, misalnya cuti sakit). Kita hanya memakai field yang Odoo izinkan.
    domain = [
        # Kalender ini ikut memuat cuti yang DITOLAK/dibatalkan, jadi status wajib disaring.
        ("state", "in", list(STATUS_CUTI)),
        ("start_datetime", "<=", datetime.combine(selesai, time.max) - timedelta(hours=7)),
        ("stop_datetime", ">=", datetime.combine(mulai, time.min) - timedelta(hours=7)),
    ]
    if departemen:
        domain.append(("department_id.name", "ilike", departemen))
    baris = env["hr.leave.report.calendar"].search(domain, order="start_datetime", limit=50)
    return {
        "rentang": f"{mulai.isoformat()} s/d {selesai.isoformat()}",
        "jumlah": len(baris),
        "cuti": [{
            "keterangan": b.name,  # berisi nama (+ jenis cuti jika user berhak melihatnya) dan lamanya
            "karyawan": b.employee_id.name,
            "departemen": b.department_id.name,
            "mulai": _tgl(b.start_datetime),
            "selesai": _tgl(b.stop_datetime),
            "status": STATUS_CUTI.get(b.state, b.state),
        } for b in baris],
    }


def cari_karyawan(env, nama=None, departemen=None, jabatan=None):
    domain = []
    if nama:
        domain.append(("name", "ilike", nama))
    if departemen:
        domain.append(("department_id.name", "ilike", departemen))
    if jabatan:
        domain.append(("job_title", "ilike", jabatan))
    if not domain:
        raise UserError("Isi minimal salah satu: nama, departemen, atau jabatan.")
    # hr.employee.public = direktori karyawan versi Odoo untuk semua user:
    # hanya data kerja (jabatan, departemen, atasan), tanpa data pribadi atau gaji.
    hasil = env["hr.employee.public"].search(domain, limit=15, order="name")
    return {"jumlah": len(hasil), "karyawan": [{
        "nama": e.name, "jabatan": e.job_title, "departemen": e.department_id.name,
        "atasan": e.parent_id.name, "kepala_departemen": e.department_id.manager_id.name,
        "email_kerja": e.work_email, "telepon_kerja": e.work_phone,
    } for e in hasil]}


def cari_kebijakan(env, pertanyaan):
    """RAG di dalam Odoo: tool hanya MENCARI pasal; LLM agent yang menyusun jawabannya (agentic RAG).

    Hak akses ditentukan record rule Odoo (dokumen rahasia gaji hanya untuk HR Manager),
    bukan oleh parameter dari pemanggil.
    """
    sumber = cari_potongan(env, pertanyaan)
    if not sumber:
        # Guardrail: tidak ada pasal yang cukup relevan -> jangan beri LLM bahan untuk mengarang.
        return {"ditemukan": False,
                "keterangan": "Tidak ada pasal di dokumen kebijakan yang bisa diakses user ini yang membahas pertanyaan tersebut."}
    return {
        "ditemukan": True,
        "pasal": [{"nomor": s.nomor, "sumber": f"{s.judul} ({s.nomor_dokumen}), {s.bagian}", "isi": s.teks}
                  for s in sumber],
        # Untuk layar: teks pasal asli bisa dibuka user, sama seperti proyek RAG pertama.
        "_tampilan": {"jenis": "sumber", "sumber": [
            {"nomor": s.nomor, "judul": s.judul, "nomor_dokumen": s.nomor_dokumen, "bagian": s.bagian, "teks": s.teks}
            for s in sumber]},
    }


# ---------------------------------------------------------------- tool tulis (lewat konfirmasi)

class _BatalkanUjiCoba(Exception):
    pass


def ajukan_cuti(env, jenis_cuti, tanggal_mulai, tanggal_selesai, alasan=None):
    emp = _karyawan_saya(env)
    jenis = env["hr.leave.type"].search([("name", "=ilike", jenis_cuti.strip())], limit=1)
    if not jenis:
        pilihan = ", ".join(env["hr.leave.type"].search([]).mapped("name"))
        raise UserError(f"Jenis cuti '{jenis_cuti}' tidak ada. Pilihan: {pilihan}.")
    mulai, selesai = date.fromisoformat(tanggal_mulai), date.fromisoformat(tanggal_selesai)
    if selesai < mulai:
        raise UserError("tanggal_selesai tidak boleh sebelum tanggal_mulai.")
    if mulai < k.hari_ini():
        raise UserError("Cuti untuk tanggal yang sudah lewat tidak bisa diajukan lewat asisten.")

    nilai = {"employee_id": emp.id, "holiday_status_id": jenis.id,
             "request_date_from": mulai, "request_date_to": selesai}
    # Uji coba di dalam savepoint: Odoo menghitung jumlah hari kerja dan menjalankan semua
    # validasinya (jatah kurang, tanggal bentrok, dll.), lalu semuanya dibatalkan.
    # Jadi user melihat kesalahan SEBELUM menekan Konfirmasi, dan tidak ada data yang tersimpan.
    try:
        with env.cr.savepoint():
            jumlah_hari = env["hr.leave"].create(nilai).number_of_days
            raise _BatalkanUjiCoba()
    except _BatalkanUjiCoba:
        pass
    env.invalidate_all()

    ringkasan = (f"{jenis.name}, {mulai.strftime('%d-%m-%Y')} s/d {selesai.strftime('%d-%m-%Y')} "
                 f"({jumlah_hari:g} hari kerja)" + (f". Alasan: {alasan}" if alasan else ""))
    usulan = env["hr.agent.usulan"].create({
        "jenis": "ajukan_cuti", "ringkasan": ringkasan,
        "data": {"employee_id": emp.id, "holiday_status_id": jenis.id, "tanggal_mulai": tanggal_mulai,
                 "tanggal_selesai": tanggal_selesai, "alasan": alasan},
    })
    return {
        "status": "BELUM DIAJUKAN - menunggu konfirmasi user",
        "usulan_id": usulan.id,
        "ringkasan": ringkasan,
        # Ditulis sebagai FAKTA, bukan kalimat perintah: model kecil cenderung menyalin
        # kalimat perintah dari hasil tool apa adanya ke user.
        "langkah_berikutnya": "User perlu menekan tombol Konfirmasi di bawah pesan ini agar cuti benar-benar diajukan.",
    }


def batalkan_cuti(env, tanggal_mulai, tanggal_selesai=None, jenis_cuti=None):
    emp = _karyawan_saya(env)
    mulai = date.fromisoformat(tanggal_mulai)
    if tanggal_selesai:
        selesai = date.fromisoformat(tanggal_selesai)
        if selesai < mulai:
            raise UserError("tanggal_selesai tidak boleh sebelum tanggal_mulai.")
        domain = [("employee_id", "=", emp.id),
                  ("request_date_from", "<=", selesai),
                  ("request_date_to", ">=", mulai)]
    else:
        domain = [("employee_id", "=", emp.id),
                  ("request_date_from", "<=", mulai),
                  ("request_date_to", ">=", mulai)]
    if jenis_cuti:
        jenis = env["hr.leave.type"].search([("name", "=ilike", jenis_cuti.strip())], limit=1)
        if not jenis:
            pilihan = ", ".join(env["hr.leave.type"].search([]).mapped("name"))
            raise UserError(f"Jenis cuti '{jenis_cuti}' tidak ada. Pilihan: {pilihan}.")
        domain.append(("holiday_status_id", "=", jenis.id))

    semua = env["hr.leave"].search(domain, order="request_date_from")
    if not semua:
        raise UserError("Tidak ditemukan pengajuan cuti Anda pada tanggal tersebut.")
    menunggu = semua.filtered(lambda c: c.state == "confirm")
    if not menunggu:
        if any(c.state in ("validate", "validate1") for c in semua):
            raise UserError("Pengajuan cuti yang sudah disetujui tidak bisa dibatalkan lewat asisten.")
        raise UserError("Hanya pengajuan cuti yang masih menunggu persetujuan yang bisa dibatalkan.")
    if len(menunggu) > 1:
        raise UserError("Ditemukan lebih dari satu pengajuan cuti yang menunggu persetujuan pada rentang tanggal itu. "
                        "Sebutkan tanggal atau jenis cuti yang lebih spesifik.")

    cuti = menunggu[0]
    tgl_mulai_cuti, tgl_selesai_cuti = cuti.request_date_from, cuti.request_date_to
    nama_jenis, jumlah_hari, cuti_id = cuti.holiday_status_id.name, cuti.number_of_days, cuti.id

    # Uji coba hapus di savepoint: Odoo memeriksa hak akses & aturan cuti sebelum usulan dibuat,
    # lalu semuanya dibatalkan sehingga data cuti tidak berubah sebelum user menekan Konfirmasi.
    try:
        with env.cr.savepoint():
            cuti.unlink()
            raise _BatalkanUjiCoba()
    except _BatalkanUjiCoba:
        pass
    env.invalidate_all()

    ringkasan = (f"Batalkan {nama_jenis}, {tgl_mulai_cuti.strftime('%d-%m-%Y')} s/d "
                 f"{tgl_selesai_cuti.strftime('%d-%m-%Y')} ({jumlah_hari:g} hari kerja)")
    usulan = env["hr.agent.usulan"].create({
        "jenis": "batalkan_cuti",
        "ringkasan": ringkasan,
        "data": {
            "employee_id": emp.id,
            "cuti_id": cuti_id,
            "jenis_cuti": nama_jenis,
            "tanggal_mulai": str(tgl_mulai_cuti),
            "tanggal_selesai": str(tgl_selesai_cuti),
        },
    })
    return {
        "status": "BELUM DIBATALKAN - menunggu konfirmasi user",
        "usulan_id": usulan.id,
        "ringkasan": ringkasan,
        "langkah_berikutnya": "User perlu menekan tombol Konfirmasi di bawah pesan ini agar pengajuan cuti benar-benar dibatalkan.",
    }


# ---------------------------------------------------------------- analitik Tim HR (Text-to-SQL)

GRUP_ANALITIK = "hr.group_hr_user"         # HR Officer ke atas
GRUP_ANALITIK_GAJI = "hr.group_hr_manager"  # hanya HR Manager yang boleh view gaji
BARIS_KE_LLM = 30


def analisis_data_hr(env, pertanyaan, penyedia):
    # Pemeriksaan kedua (yang pertama: tool ini tidak didaftarkan untuk user non-HR).
    if not env.user.has_group(GRUP_ANALITIK):
        raise AccessError("Analitik data HR hanya untuk Tim HR.")
    peran = "hr_manager" if env.user.has_group(GRUP_ANALITIK_GAJI) else "hr"
    nilai_contoh = {"departemen": env["hr.department"].search([]).mapped("name"),
                    "jenis_cuti": env["hr.leave.type"].search([]).mapped("name")}
    hasil = jawab_dengan_sql(penyedia, pertanyaan, peran, k.hari_ini(), nilai_contoh)

    if hasil["status"] == "ditolak":
        raise AccessError(hasil["alasan"])
    if hasil["status"] == "tidak_bisa":
        raise UserError("Pertanyaan ini tidak bisa dijawab dari data analitik HR yang tersedia.")
    if hasil["status"] == "gagal":
        raise UserError("Gagal menyusun query yang benar setelah beberapa kali mencoba. "
                        "Coba ulangi dengan pertanyaan yang lebih spesifik.")
    nilai = [[_nilai_json(v) for v in b] for b in hasil["baris"]]
    baris = [dict(zip(hasil["kolom"], b)) for b in nilai]
    return {
        "sql": hasil["sql"],
        "jumlah_baris": len(baris),
        "baris": baris[:BARIS_KE_LLM],
        "catatan": ("Hanya sebagian baris yang diberikan ke asisten; tabel lengkap ditampilkan ke user."
                    if len(baris) > BARIS_KE_LLM else "Semua baris diberikan."),
        "perbaikan_sql": len(hasil["percobaan"]),
        # Data untuk LAYAR, bukan untuk LLM: loop agent memisahkan kunci berawalan "_" sebelum
        # hasil dikirim ke model, lalu meneruskannya ke widget sebagai tabel. User melihat angka
        # persis dari database, bukan angka yang ditulis ulang oleh AI.
        "_tampilan": {"jenis": "tabel", "judul": pertanyaan, "sql": hasil["sql"], "kolom": hasil["kolom"],
                      "baris": nilai, "terpotong": hasil["terpotong"]},
    }


def _nilai_json(v):
    """Decimal/tanggal dari PostgreSQL -> tipe yang bisa dikirim sebagai JSON."""
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


# ---------------------------------------------------------------- daftar tool

def daftar_alat(env, penyedia: str) -> list[Alat]:
    jenis_cuti = env["hr.leave.type"].search([]).mapped("name")
    tanggal = {"type": "string", "description": "Format YYYY-MM-DD"}
    alat = [
        Alat("profil_saya", "Data kerja user yang sedang login: nama, jabatan, departemen, atasan, penyetuju cuti.",
             _objek(), profil_saya),
        Alat("sisa_cuti", "Saldo cuti user yang sedang login (jatah, sudah diambil, sisa, yang menunggu "
                          "persetujuan) dan daftar pengajuan cutinya yang akan datang.",
             _objek(), sisa_cuti),
        Alat("daftar_cuti", "Siapa saja yang cuti dalam rentang tanggal tertentu (cuti disetujui dan yang "
                            "menunggu persetujuan). Bisa disaring per departemen.",
             _objek({"tanggal_mulai": tanggal, "tanggal_selesai": tanggal,
                     "departemen": {"type": "string", "description": "Nama departemen (opsional)"}},
                    ["tanggal_mulai", "tanggal_selesai"]),
             daftar_cuti, bidang_tanggal=("tanggal_mulai", "tanggal_selesai")),
        Alat("cari_karyawan", "Cari rekan kerja di direktori perusahaan: jabatan, departemen, atasan, kontak kerja. "
                              "Tidak berisi data pribadi atau gaji.",
             _objek({"nama": {"type": "string"}, "departemen": {"type": "string"},
                     "jabatan": {"type": "string"}}),
             cari_karyawan),
        Alat("cari_kebijakan", "Mencari pasal di dokumen resmi peraturan dan kebijakan HR perusahaan (aturan cuti, "
                               "lembur, reimburse, BPJS, gaji, resign, dll.) yang boleh dibaca user ini. "
                               "Mengembalikan teks pasal bernomor untuk dijadikan dasar jawaban.",
             _objek({"pertanyaan": {"type": "string", "description": "Pertanyaan kebijakan, kalimat lengkap"}},
                    ["pertanyaan"]),
             cari_kebijakan),
        Alat("ajukan_cuti", "Menyiapkan pengajuan cuti HANYA untuk user yang sedang login sendiri (tidak bisa untuk "
                            "orang lain). TIDAK langsung mengajukan: hasilnya usulan yang baru dijalankan setelah "
                            "user menekan tombol Konfirmasi.",
             _objek({"jenis_cuti": {"type": "string", "enum": jenis_cuti},
                     "tanggal_mulai": tanggal, "tanggal_selesai": tanggal,
                     "alasan": {"type": "string", "description": "Alasan singkat (opsional)"}},
                    ["jenis_cuti", "tanggal_mulai", "tanggal_selesai"]),
             ajukan_cuti, mengubah_data=True, bidang_tanggal=("tanggal_mulai", "tanggal_selesai")),
        Alat("batalkan_cuti", "Menyiapkan pembatalan pengajuan cuti HANYA milik user yang sedang login sendiri yang masih "
                              "menunggu persetujuan (tidak bisa untuk orang lain atau cuti yang sudah disetujui). "
                              "TIDAK langsung membatalkan: hasilnya usulan yang baru dijalankan setelah user menekan "
                              "tombol Konfirmasi.",
             _objek({"tanggal_mulai": tanggal,
                     "tanggal_selesai": tanggal,
                     "jenis_cuti": {"type": "string", "enum": jenis_cuti}},
                    ["tanggal_mulai"]),
             batalkan_cuti, mengubah_data=True, bidang_tanggal=("tanggal_mulai", "tanggal_selesai")),
    ]
    # Lapis 0 keamanan Text-to-SQL: tool ini bahkan tidak terlihat oleh LLM jika user bukan Tim HR.
    if env.user.has_group(GRUP_ANALITIK):
        alat.append(Alat(
            "analisis_data_hr",
            "KHUSUS TIM HR. Menjawab pertanyaan analitik/statistik dari data HR seluruh perusahaan dengan SQL: "
            "jumlah karyawan, rata-rata masa kerja/umur, total dan tren cuti per departemen/jenis/bulan, "
            "jatah cuti, kontrak yang akan berakhir"
            + (", dan statistik gaji" if env.user.has_group(GRUP_ANALITIK_GAJI) else "") + ".",
            _objek({"pertanyaan": {"type": "string", "description": "Pertanyaan analitik, kalimat lengkap"}},
                   ["pertanyaan"]),
            lambda env, pertanyaan: analisis_data_hr(env, pertanyaan, penyedia)))
    return alat
