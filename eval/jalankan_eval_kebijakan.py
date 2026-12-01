"""Eval retrieval kebijakan HR (RAG di dalam Odoo), tanpa LLM.

    python -m eval.jalankan_eval_kebijakan

Menjalankan scripts/eval_kebijakan.py di dalam container lalu mencetak tabel
yang sama dengan proyek hybrid-rag-hr-assistant.
"""
import json
import subprocess
from pathlib import Path

FOLDER = Path(__file__).resolve().parent


def main():
    soal = json.loads((FOLDER / "soal_kebijakan.json").read_text(encoding="utf-8"))["soal"]
    perintah = ["docker", "compose", "exec", "-T", "-e", f"SOAL_KEBIJAKAN={json.dumps(soal, ensure_ascii=False)}",
                "odoo", "sh", "-c",
                "odoo shell -d hr_agent --db_host=$HOST --db_user=$USER --db_password=$PASSWORD "
                "--no-http --log-level=warn < /mnt/scripts/eval_kebijakan.py"]
    keluaran = subprocess.run(perintah, cwd=FOLDER.parent, capture_output=True, text=True, encoding="utf-8").stdout
    hasil = [json.loads(b[6:]) for b in keluaran.splitlines() if b.startswith("HASIL ")]
    (FOLDER / "hasil").mkdir(exist_ok=True)
    (FOLDER / "hasil" / "hasil_kebijakan.json").write_text(json.dumps(hasil, indent=1), encoding="utf-8")

    print("| Mode pencarian | Umum | Istilah persis | Total hit@4 | Potongan rahasia bocor (karyawan + HR Officer) | Gagal |")
    print("|---|---|---|---|---|---|")
    for h in hasil:
        u, i = h["hit"]["umum"], h["hit"]["istilah"]
        total = f"{u[0] + i[0]}/{u[1] + i[1]} ({(u[0] + i[0]) / (u[1] + i[1]):.0%})"
        print(f"| {h['mode']} | {u[0]}/{u[1]} | {i[0]}/{i[1]} | {total} | {h['bocor']} | {', '.join(h['gagal']) or '-'} |")


if __name__ == "__main__":
    main()
