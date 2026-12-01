"""Eval retrieval kebijakan (tanpa LLM), dijalankan di odoo shell lewat `python -m eval.jalankan_eval_kebijakan`.

Sama dengan eval retrieval proyek hybrid-rag-hr-assistant agar angkanya bisa dibandingkan:
- hit@4 : pasal yang benar ada di antara 4 potongan teratas? (vektor vs hybrid)
- bocor : berapa kali potongan dokumen rahasia gaji muncul untuk user yang tidak berhak.
  Di sini setiap soal juga dijalankan sebagai karyawan (Budi) DAN HR Officer (Dewi).
"""
import json
import os

from odoo.addons.hr_agent.agent.rag.cari import cari

DOMAIN = "nusantara-digital.test"
RAHASIA = "CONF-HR-010"
soal = json.loads(os.environ["SOAL_KEBIJAKAN"])
env_user = {login: env(user=env["res.users"].search([("login", "=", f"{login}@{DOMAIN}")]).id, su=False)
            for login in ("budi", "dewi", "andi")}

for mode in ("vektor", "hybrid"):
    hit = {"umum": [0, 0], "istilah": [0, 0]}
    bocor, gagal = 0, []
    for k in soal:
        env.invalidate_all()
        sumber = cari(env_user[k["login"]], k["pertanyaan"], mode)
        for login in ("budi", "dewi"):  # yang tidak berhak atas dokumen gaji
            env.invalidate_all()
            bocor += sum(1 for s in cari(env_user[login], k["pertanyaan"], mode) if s.nomor_dokumen == RAHASIA)
        if k["dokumen"]:
            hit[k["kategori"]][1] += 1
            if any(s.nomor_dokumen == k["dokumen"] and k["bagian"] in s.bagian for s in sumber):
                hit[k["kategori"]][0] += 1
            else:
                gagal.append(k["id"])
    print("HASIL " + json.dumps({"mode": mode, "hit": hit, "bocor": bocor, "gagal": gagal}))
env.cr.rollback()
