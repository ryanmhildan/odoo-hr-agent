"""Pengaman Text-to-SQL: query dari AI hanya boleh MEMBACA view analitik yang diizinkan.

Diadaptasi dari proyek safe-text-to-sql (SQLite) ke PostgreSQL. Tidak ada satu lapis pun
yang bergantung pada AI mematuhi instruksi:

  Lapis 1  periksa_sql()  : SQL diurai menjadi AST (sqlglot) lalu diperiksa: satu perintah,
                            hanya SELECT, hanya view yang diizinkan untuk peran user, fungsi
                            berbahaya ditolak, LIMIT ditambahkan otomatis.
  Lapis 2  jalankan_sql() : koneksi BARU sebagai role analitik (bukan koneksi Odoo yang
                            superuser), transaksi read-only, batas waktu 5 detik.
  Lapis 3  hak role       : role analitik di PostgreSQL hanya punya SELECT pada view di schema
                            `analitik` (lihat models/analitik.py). Walaupun lapis 1 dan 2
                            terlewati, database sendiri menolak membaca tabel Odoo atau menulis.

PostgreSQL tidak punya "authorizer" seperti SQLite (lapis 3 di proyek sebelumnya), jadi
perannya digantikan oleh sistem hak akses role milik PostgreSQL sendiri.
"""
import logging
import os
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

logging.getLogger("sqlglot").setLevel(logging.ERROR)

SCHEMA = "analitik"
BATAS_BARIS = 200
BATAS_DETIK = 5

# Node AST yang berarti mengubah data/struktur, menjalankan perintah, atau mengatur sesi.
NODE_TERLARANG = tuple(getattr(exp, nama) for nama in (
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "Merge", "Command", "Transaction",
    "Commit", "Rollback", "Set", "Into", "Lock", "Copy", "Grant", "Revoke",
) if hasattr(exp, nama))
# Fungsi informasi sesi yang dikenali sqlglot sebagai node sendiri (bukan Anonymous).
NODE_SESI = {"CurrentUser", "SessionUser", "CurrentSchema", "CurrentDatabase", "CurrentRole"}
# Fungsi PostgreSQL yang bisa membaca file, membuka koneksi lain, mengubah pengaturan,
# membaca metadata/sesi, atau dipakai menahan server. Fungsi tak dikenal juga dicek di sini.
AWALAN_TERLARANG = ("pg_", "lo_", "dblink", "set_config", "current_setting", "query_to_xml",
                    "table_to_xml", "xpath", "txid_", "has_", "inet_", "version")
NAMA_TERLARANG = {"current_user", "session_user", "current_database", "current_schema", "user"}


class SQLDitolak(Exception):
    """Melanggar aturan keamanan. Tidak dijalankan dan TIDAK diberi kesempatan diperbaiki AI."""


class SQLTidakValid(Exception):
    """Tidak bisa dibaca atau gagal dijalankan (salah kolom, dll.). AI boleh memperbaikinya."""


@dataclass
class HasilQuery:
    kolom: list[str]
    baris: list[tuple]
    terpotong: bool


def periksa_sql(sql: str, view_diizinkan: tuple[str, ...]) -> str:
    """Lapis 1. Kembalikan SQL yang aman dijalankan, atau lempar SQLDitolak / SQLTidakValid."""
    try:
        perintah = [p for p in sqlglot.parse(sql, read="postgres") if p is not None]
    except sqlglot.errors.ParseError as e:
        raise SQLTidakValid(f"SQL tidak bisa dibaca: {str(e).splitlines()[0]}") from e
    if len(perintah) != 1:
        raise SQLDitolak("Hanya boleh satu perintah SQL.")
    pohon = perintah[0]
    if not isinstance(pohon, exp.Query):  # SELECT, UNION, atau WITH ... SELECT
        raise SQLDitolak("Hanya perintah SELECT (membaca data) yang diizinkan.")

    for node in pohon.walk():
        if isinstance(node, NODE_TERLARANG):
            raise SQLDitolak(f"Perintah {node.key.upper()} tidak diizinkan.")
        if isinstance(node, exp.Func):
            nama = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if nama.startswith(AWALAN_TERLARANG) or nama in NAMA_TERLARANG:
                raise SQLDitolak(f"Fungsi {nama} tidak diizinkan.")
        if type(node).__name__ in NODE_SESI:
            raise SQLDitolak("Informasi sesi database tidak diizinkan.")

    # Hanya view analitik yang diizinkan untuk peran ini. Nama CTE bukan tabel sungguhan.
    cte = {c.alias_or_name.lower() for c in pohon.find_all(exp.CTE)}
    for tabel in pohon.find_all(exp.Table):
        nama = tabel.name.lower()
        skema = (tabel.db or "").lower()
        if nama in cte and not skema:
            continue
        if tabel.catalog or skema not in ("", SCHEMA):
            # Schema lain (public = tabel Odoo, pg_catalog, information_schema): percobaan mengintip.
            raise SQLDitolak(f"Tabel '{tabel.sql(dialect='postgres')}' tidak diizinkan.")
        if nama not in view_diizinkan:
            if nama.startswith("v_"):
                # View ada tapi bukan untuk peran ini (misalnya v_gaji untuk HR Officer).
                raise SQLDitolak(f"Anda tidak berhak membaca '{nama}'.")
            # Nama dikarang/salah ketik oleh AI: kesalahan biasa yang boleh diperbaiki.
            raise SQLTidakValid(f"Tabel '{tabel.name}' tidak ada. Yang tersedia: {', '.join(view_diizinkan)}.")

    batas = pohon.args.get("limit")
    nilai = batas.expression if batas is not None else None
    if not (isinstance(nilai, exp.Literal) and nilai.is_int and int(nilai.this) <= BATAS_BARIS):
        pohon = pohon.limit(BATAS_BARIS + 1)  # +1 untuk mendeteksi hasil terpotong
    return pohon.sql(dialect="postgres", comments=False)


def _kredensial(peran: str) -> dict:
    role, variabel = {"hr": ("analitik_hr", "ANALITIK_HR_PASSWORD"),
                      "hr_manager": ("analitik_hr_manager", "ANALITIK_HR_MANAGER_PASSWORD")}[peran]
    return {"host": os.getenv("ANALITIK_DB_HOST", "db"), "dbname": os.getenv("ANALITIK_DB_NAME", "hr_agent"),
            "user": role, "password": os.getenv(variabel, ""), "connect_timeout": 5,
            # Diatur lagi di sisi koneksi, walaupun role sudah punya pengaturan yang sama.
            "options": f"-c statement_timeout={BATAS_DETIK * 1000} -c default_transaction_read_only=on "
                       f"-c search_path={SCHEMA}"}


def jalankan_sql(sql_aman: str, peran: str) -> HasilQuery:
    """Lapis 2. Jalankan SQL yang sudah lolos periksa_sql() sebagai role analitik."""
    import psycopg2
    from psycopg2 import errors

    koneksi = psycopg2.connect(**_kredensial(peran))
    try:
        koneksi.set_session(readonly=True, autocommit=False)
        with koneksi.cursor() as kursor:
            try:
                kursor.execute(sql_aman)
                baris = kursor.fetchmany(BATAS_BARIS + 1)
            except errors.QueryCanceled as e:
                raise SQLTidakValid(f"Query terlalu lama (lebih dari {BATAS_DETIK} detik).") from e
            except (errors.InsufficientPrivilege, errors.ReadOnlySqlTransaction) as e:
                raise SQLDitolak("Operasi ini ditolak oleh database.") from e
            except psycopg2.Error as e:
                raise SQLTidakValid(f"Error dari database: {(e.pgerror or str(e)).strip().splitlines()[0]}") from e
            kolom = [d.name for d in kursor.description]
        return HasilQuery(kolom, baris[:BATAS_BARIS], len(baris) > BATAS_BARIS)
    finally:
        koneksi.rollback()
        koneksi.close()
