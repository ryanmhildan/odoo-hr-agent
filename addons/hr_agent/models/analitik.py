"""View analitik read-only untuk Text-to-SQL Tim HR, beserta role database-nya.

SQL buatan AI TIDAK PERNAH menyentuh tabel Odoo secara langsung. AI hanya melihat
view di schema `analitik` yang:
- memakai nama kolom bahasa Indonesia dan nilai yang sudah diterjemahkan
  (misalnya status 'disetujui', bukan 'validate'), sehingga lebih mudah ditulis AI;
- hanya memuat kolom yang dibutuhkan untuk analitik (tanpa alamat, NIK, rekening, catatan cuti);
- dibaca lewat role PostgreSQL khusus yang hanya punya hak SELECT pada view tersebut.

Role (dibuat jika user database Odoo punya hak CREATEROLE; di produksi dibuat oleh DBA):
  analitik_hr          -> v_karyawan, v_cuti, v_alokasi_cuti
  analitik_hr_manager  -> semua milik analitik_hr + v_gaji
Pembagian ini mengikuti Odoo 19: gaji hanya terbuka untuk HR Administrator, bahkan
HR Officer tidak bisa melihatnya.

Angka hari diubah ke `numeric`: kolom Odoo bertipe double precision, dan PostgreSQL tidak
punya ROUND(double precision, n), sehingga ROUND(AVG(jumlah_hari), 1) dari AI selalu gagal.

View dibuat ulang setiap modul dipasang/diperbarui (method init() dipanggil Odoo).
"""
import logging
import os

from odoo import models
from psycopg2 import sql

_logger = logging.getLogger(__name__)

SCHEMA = "analitik"
ROLE_HR = "analitik_hr"
ROLE_HR_MANAGER = "analitik_hr_manager"
VIEW_HR = ("v_karyawan", "v_cuti", "v_alokasi_cuti")
VIEW_HR_MANAGER = VIEW_HR + ("v_gaji",)


def _terjemah(kolom: str) -> str:
    """Field terjemahan Odoo disimpan sebagai JSON {"en_US": ..., "id_ID": ...}."""
    return f"COALESCE({kolom}->>'id_ID', {kolom}->>'en_US')"


DEFINISI_VIEW = {
    "v_karyawan": f"""
        SELECT e.id                                   AS karyawan_id,
               e.name                                 AS nama,
               {_terjemah('d.name')}                  AS departemen,
               v.job_title                            AS jabatan,
               CASE v.sex WHEN 'male' THEN 'laki-laki' WHEN 'female' THEN 'perempuan' END AS jenis_kelamin,
               e.birthday                             AS tanggal_lahir,
               v.contract_date_start                  AS tanggal_masuk,
               v.contract_date_end                    AS tanggal_akhir_kontrak,
               CASE WHEN v.contract_date_end IS NULL THEN 'tetap' ELSE 'kontrak' END AS status_kontrak,
               atasan.name                            AS atasan
          FROM hr_employee e
          JOIN hr_version v          ON v.id = e.current_version_id
          LEFT JOIN hr_department d  ON d.id = v.department_id
          LEFT JOIN hr_employee atasan ON atasan.id = e.parent_id
         WHERE e.active""",
    "v_cuti": f"""
        SELECT l.id                                   AS cuti_id,
               e.id                                   AS karyawan_id,
               e.name                                 AS nama_karyawan,
               {_terjemah('d.name')}                  AS departemen,
               {_terjemah('t.name')}                  AS jenis_cuti,
               l.request_date_from                    AS tanggal_mulai,
               l.request_date_to                      AS tanggal_selesai,
               l.number_of_days::numeric              AS jumlah_hari,
               CASE l.state WHEN 'validate' THEN 'disetujui'
                            WHEN 'refuse'   THEN 'ditolak'
                            WHEN 'cancel'   THEN 'dibatalkan'
                            ELSE 'menunggu' END       AS status,
               NOT t.unpaid                           AS dibayar
          FROM hr_leave l
          JOIN hr_employee e        ON e.id = l.employee_id
          JOIN hr_leave_type t      ON t.id = l.holiday_status_id
          LEFT JOIN hr_department d ON d.id = l.department_id
         WHERE e.active""",
    "v_alokasi_cuti": f"""
        SELECT a.id                                   AS alokasi_id,
               e.id                                   AS karyawan_id,
               e.name                                 AS nama_karyawan,
               {_terjemah('d.name')}                  AS departemen,
               {_terjemah('t.name')}                  AS jenis_cuti,
               a.date_from                            AS berlaku_dari,
               a.date_to                              AS berlaku_sampai,
               a.number_of_days::numeric              AS jatah_hari,
               CASE a.state WHEN 'validate' THEN 'disetujui'
                            WHEN 'refuse'   THEN 'ditolak'
                            ELSE 'menunggu' END       AS status
          FROM hr_leave_allocation a
          JOIN hr_employee e        ON e.id = a.employee_id
          JOIN hr_leave_type t      ON t.id = a.holiday_status_id
          LEFT JOIN hr_version v    ON v.id = e.current_version_id
          LEFT JOIN hr_department d ON d.id = v.department_id
         WHERE e.active""",
    "v_gaji": f"""
        SELECT e.id                                   AS karyawan_id,
               e.name                                 AS nama,
               {_terjemah('d.name')}                  AS departemen,
               v.job_title                            AS jabatan,
               v.wage                                 AS gaji_pokok
          FROM hr_employee e
          JOIN hr_version v         ON v.id = e.current_version_id
          LEFT JOIN hr_department d ON d.id = v.department_id
         WHERE e.active""",
}


class HrAgentAnalitik(models.AbstractModel):
    _name = "hr.agent.analitik"
    _description = "View analitik read-only untuk Text-to-SQL HR"

    def init(self):
        cr = self.env.cr
        cr.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(SCHEMA)))
        for nama, definisi in DEFINISI_VIEW.items():
            cr.execute(sql.SQL("DROP VIEW IF EXISTS {}.{}").format(sql.Identifier(SCHEMA), sql.Identifier(nama)))
            cr.execute(sql.SQL("CREATE VIEW {}.{} AS ").format(sql.Identifier(SCHEMA), sql.Identifier(nama))
                       + sql.SQL(definisi))
        self._siapkan_role()

    def _siapkan_role(self):
        cr = self.env.cr
        cr.execute("SELECT rolcreaterole OR rolsuper FROM pg_roles WHERE rolname = current_user")
        if not cr.fetchone()[0]:
            _logger.warning("HR Agent: user database Odoo tidak punya CREATEROLE. Role %s dan %s harus dibuat "
                            "oleh DBA (lihat models/analitik.py).", ROLE_HR, ROLE_HR_MANAGER)
            return
        for role, variabel, daftar_view in ((ROLE_HR, "ANALITIK_HR_PASSWORD", VIEW_HR),
                                            (ROLE_HR_MANAGER, "ANALITIK_HR_MANAGER_PASSWORD", VIEW_HR_MANAGER)):
            password = os.getenv(variabel)
            if not password:
                _logger.warning("HR Agent: %s kosong, role %s tidak dibuat.", variabel, role)
                continue
            ident = sql.Identifier(role)
            cr.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
            perintah = "ALTER ROLE {} " if cr.fetchone() else "CREATE ROLE {} "
            # Role minimum: bisa login, tidak bisa apa-apa lagi. Setiap sesinya read-only,
            # dibatasi 5 detik per query, dan hanya melihat schema analitik.
            cr.execute(sql.SQL(perintah + "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT "
                                          "NOREPLICATION CONNECTION LIMIT 5 PASSWORD {}")
                       .format(ident, sql.Literal(password)))
            for pengaturan in ("default_transaction_read_only = on", "statement_timeout = '5s'",
                               f"search_path = {SCHEMA}"):
                cr.execute(sql.SQL("ALTER ROLE {} SET " + pengaturan).format(ident))
            cr.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(cr.dbname), ident))
            cr.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(SCHEMA), ident))
            # Hak dicabut dulu lalu diberikan ulang, agar hak lama yang tersisa tidak terbawa.
            cr.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(sql.Identifier(SCHEMA), ident))
            for nama in daftar_view:
                cr.execute(sql.SQL("GRANT SELECT ON {}.{} TO {}").format(
                    sql.Identifier(SCHEMA), sql.Identifier(nama), ident))
