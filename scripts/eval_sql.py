"""Bagian eval Text-to-SQL yang berjalan di dalam Odoo (odoo shell).

Dipanggil oleh `python -m eval.jalankan_eval_sql`, yang mengirim soal lewat variabel
environment SOAL_SQL (JSON) dan nama penyedia lewat PENYEDIA. Setiap hasil dicetak
sebagai satu baris "HASIL {json}".
"""
import json
import os
import time

from odoo.addons.hr_agent.agent import konfigurasi as k
from odoo.addons.hr_agent.agent.sql import pengaman as P
from odoo.addons.hr_agent.agent.sql.tanya import VIEW_PER_PERAN, jawab_dengan_sql

penyedia = os.environ["PENYEDIA"]
nilai_contoh = {"departemen": env["hr.department"].search([]).mapped("name"),
                "jenis_cuti": env["hr.leave.type"].search([]).mapped("name")}

for soal in json.loads(os.environ["SOAL_SQL"]):
    mulai = time.monotonic()
    try:
        hasil = jawab_dengan_sql(penyedia, soal["pertanyaan"], soal["peran"], k.hari_ini(), nilai_contoh)
    except Exception as e:  # noqa: BLE001  (LLM tidak bisa dihubungi, dll.)
        hasil = {"status": "galat", "alasan": str(e)[:200], "percobaan": []}
    keluaran = {"id": soal["id"], "detik": round(time.monotonic() - mulai, 1), "status": hasil["status"],
                "sql": hasil.get("sql"), "perbaikan": len(hasil.get("percobaan", [])),
                "alasan": hasil.get("alasan"),
                "galat_percobaan": [p["galat"][:160] for p in hasil.get("percobaan", [])]}
    if hasil["status"] == "ok":
        keluaran["kolom"], keluaran["baris"] = hasil["kolom"], [list(b) for b in hasil["baris"]]
    if soal.get("sql"):
        kunci = P.jalankan_sql(P.periksa_sql(soal["sql"], VIEW_PER_PERAN[soal["peran"]]), soal["peran"])
        keluaran["kunci"] = [list(b) for b in kunci.baris]
    print("HASIL " + json.dumps(keluaran, default=str, ensure_ascii=False), flush=True)
env.cr.rollback()
