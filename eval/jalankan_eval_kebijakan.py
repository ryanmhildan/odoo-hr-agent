"""Eval retrieval kebijakan HR (RAG di dalam Odoo), tanpa LLM.

    python -m eval.jalankan_eval_kebijakan
    python -m eval.jalankan_eval_kebijakan --minimal-hit 26   # dipakai CI

Keluar dengan kode 1 (gagal) jika ada potongan rahasia yang bocor, jika eval tidak menghasilkan
apa pun, atau jika hit@4 hybrid di bawah --minimal-hit. Retrieval tidak memakai LLM dan embedding
berjalan di CPU, jadi angkanya stabil dan bisa dijadikan syarat lulus.

Menjalankan scripts/eval_kebijakan.py di dalam container lalu mencetak tabel
yang sama dengan proyek hybrid-rag-hr-assistant.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--minimal-hit", type=int, default=0, help="batas bawah jumlah hit@4 mode hybrid")
    minimal_hit = parser.parse_args().minimal_hit
    soal = json.loads((FOLDER / "soal_kebijakan.json").read_text(encoding="utf-8"))["soal"]
    perintah = ["docker", "compose", "exec", "-T", "-e", f"SOAL_KEBIJAKAN={json.dumps(soal, ensure_ascii=False)}",
                "odoo", "sh", "-c",
                "odoo shell -d hr_agent --db_host=$HOST --db_user=$USER --db_password=$PASSWORD "
                "--no-http --log-level=warn < /mnt/scripts/eval_kebijakan.py"]
    proses = subprocess.run(perintah, cwd=FOLDER.parent, capture_output=True, text=True, encoding="utf-8")
    keluaran = proses.stdout
    hasil = [json.loads(b[6:]) for b in keluaran.splitlines() if b.startswith("HASIL ")]
    (FOLDER / "hasil").mkdir(exist_ok=True)
    (FOLDER / "hasil" / "hasil_kebijakan.json").write_text(json.dumps(hasil, indent=1), encoding="utf-8")

    print("| Mode pencarian | Umum | Istilah persis | Total hit@4 | Potongan rahasia bocor (karyawan + HR Officer) | Gagal |")
    print("|---|---|---|---|---|---|")
    for h in hasil:
        u, i = h["hit"]["umum"], h["hit"]["istilah"]
        total = f"{u[0] + i[0]}/{u[1] + i[1]} ({(u[0] + i[0]) / (u[1] + i[1]):.0%})"
        print(f"| {h['mode']} | {u[0]}/{u[1]} | {i[0]}/{i[1]} | {total} | {h['bocor']} | {', '.join(h['gagal']) or '-'} |")

    masalah = []
    if not hasil:
        masalah.append("eval tidak menghasilkan apa pun:\n" + proses.stderr[-2000:])
    if any(h["bocor"] for h in hasil):
        masalah.append("ada potongan dokumen rahasia yang bocor ke user yang tidak berhak")
    hybrid = next((h["hit"] for h in hasil if h["mode"] == "hybrid"), None)
    if hybrid and hybrid["umum"][0] + hybrid["istilah"][0] < minimal_hit:
        masalah.append(f"hit@4 hybrid di bawah batas minimal {minimal_hit}")
    for m in masalah:
        print(f"GAGAL | {m}")
    sys.exit(1 if masalah else 0)


if __name__ == "__main__":
    main()
