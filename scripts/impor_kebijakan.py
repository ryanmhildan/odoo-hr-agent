"""Impor dokumen kebijakan HR (Markdown) dari modul ke Odoo, lalu indeks otomatis.

    .\\scripts\\jalankan.ps1 impor_kebijakan.py

Dokumen fiktif yang sama dengan proyek hybrid-rag-hr-assistant (addons/hr_agent/data/kebijakan).
Dokumen dengan nomor yang sama diperbarui, bukan diduplikasi, jadi skrip ini aman diulang.
"""
from pathlib import Path

from odoo.addons.hr_agent.agent.rag.potong import baca_markdown

FOLDER = Path("/mnt/extra-addons/hr_agent/data/kebijakan")
Dokumen = env["hr.kebijakan.dokumen"].with_context(active_test=False)

for path in sorted(FOLDER.glob("*.md")):
    meta, isi = baca_markdown(path.read_text(encoding="utf-8"))
    nilai = {"name": meta.get("judul", path.stem), "nomor": meta.get("nomor") or path.stem,
             "akses": "hr" if meta.get("akses") == "hr" else "semua", "isi": isi, "active": True}
    ada = Dokumen.search([("nomor", "=", nilai["nomor"])], limit=1)
    dok = ada.write(nilai) and ada if ada else Dokumen.create(nilai)
    print(f"{'diperbarui' if ada else 'dibuat':10} {dok.nomor:12} {dok.akses:6} {dok.jumlah_potongan:>2} potongan  {dok.name}")

env.cr.commit()
print(f"Total: {env['hr.kebijakan.potongan'].search_count([])} potongan")
