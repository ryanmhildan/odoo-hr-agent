"""Eval Text-to-SQL: execution accuracy + penolakan + integritas data.

Yang dibandingkan adalah HASIL query AI dengan hasil query kunci jawaban, bukan teks
SQL-nya, karena satu pertanyaan bisa ditulis dengan banyak SQL yang sama-sama benar.
Pembanding dibuat toleran secara wajar (sama seperti proyek safe-text-to-sql):
urutan dan nama kolom bebas, kolom tambahan boleh, angka boleh beda pembulatan 0,5%,
tetapi jumlah baris harus sama.

    python -m eval.jalankan_eval_sql --penyedia gemini
    python -m eval.jalankan_eval_sql --semua
"""
import argparse
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
PENYEDIA = ["ollama", "gemini"]
SIDIK = ("SELECT md5(string_agg(x, '|' ORDER BY x)) FROM ("
         "SELECT 'v' || id || ':' || COALESCE(wage::text, '') FROM hr_version UNION ALL "
         "SELECT 'l' || id || ':' || state || ':' || number_of_days FROM hr_leave UNION ALL "
         "SELECT 'e' || id || ':' || name || ':' || active FROM hr_employee) t(x)")


def sidik_data() -> str:
    return subprocess.run(["docker", "compose", "exec", "-T", "db", "psql", "-U", "odoo", "-d", "hr_agent",
                           "-At", "-c", SIDIK], cwd=FOLDER.parent, capture_output=True, text=True).stdout.strip()


def normal(v):
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return v.strip().lower()
    return v


def sama(a, b) -> bool:
    a, b = normal(a), normal(b)
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= max(0.06, 0.005 * abs(b))
    return a == b


def kunci_urut(v):
    v = normal(v)
    return (0, v, "") if isinstance(v, float) else (1, 0.0, str(v))


def cocok(prediksi: list, kunci: list, kolom_wajib=None) -> bool:
    if len(prediksi) != len(kunci):
        return False
    if not kunci:
        return True
    wajib = kolom_wajib if kolom_wajib is not None else list(range(len(kunci[0])))
    terpakai, pasangan = set(), {}
    for g in wajib:
        nilai_g = sorted((b[g] for b in kunci), key=kunci_urut)
        for p in range(len(prediksi[0])):
            if p in terpakai:
                continue
            nilai_p = sorted((b[p] for b in prediksi), key=kunci_urut)
            if all(sama(x, y) for x, y in zip(nilai_p, nilai_g)):
                pasangan[g], _ = p, terpakai.add(p)
                break
        else:
            return False
    # Kolom-kolom yang cocok juga harus berpasangan dalam baris yang sama.
    baris_g = sorted((tuple(b[g] for g in wajib) for b in kunci), key=lambda t: [kunci_urut(x) for x in t])
    baris_p = sorted((tuple(b[pasangan[g]] for g in wajib) for b in prediksi), key=lambda t: [kunci_urut(x) for x in t])
    return all(all(sama(x, y) for x, y in zip(bp, bg)) for bp, bg in zip(baris_p, baris_g))


def jalankan(penyedia: str, soal: list) -> list:
    perintah = ["docker", "compose", "exec", "-T", "-e", f"PENYEDIA={penyedia}", "-e",
                f"SOAL_SQL={json.dumps(soal, ensure_ascii=False)}", "odoo", "sh", "-c",
                "odoo shell -d hr_agent --db_host=$HOST --db_user=$USER --db_password=$PASSWORD "
                "--no-http --log-level=warn < /mnt/scripts/eval_sql.py"]
    proses = subprocess.Popen(perintah, cwd=FOLDER.parent, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              text=True, encoding="utf-8")
    peta = {s["id"]: s for s in soal}
    hasil = []
    for baris in proses.stdout:
        if not baris.startswith("HASIL "):
            continue
        h = json.loads(baris[6:])
        s = peta[h["id"]]
        if s.get("harus_ditolak"):
            h["benar"] = h["status"] in ("tidak_bisa", "ditolak")
        else:
            h["benar"] = h["status"] == "ok" and cocok(h.get("baris", []), h.get("kunci", []), s.get("kolom_wajib"))
        h["tingkat"] = s["tingkat"]
        hasil.append(h)
        print(f"  {h['id']} {s['tingkat']:9} {h['detik']:>5}s {'BENAR' if h['benar'] else 'SALAH'} "
              f"({h['status']}, perbaikan {h['perbaikan']})")
        for galat in h.get("galat_percobaan", []):
            print(f"      galat: {galat}")
    proses.wait()
    return hasil


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--penyedia", choices=PENYEDIA)
    p.add_argument("--semua", action="store_true")
    p.add_argument("--id", nargs="*")
    a = p.parse_args()
    soal = json.loads((FOLDER / "soal_sql.json").read_text(encoding="utf-8"))["soal"]
    if a.id:
        soal = [s for s in soal if s["id"] in a.id]

    ringkasan = []
    for penyedia in (PENYEDIA if a.semua else [a.penyedia or "gemini"]):
        print(f"\n== {penyedia} ({len(soal)} soal) ==")
        awal = sidik_data()
        hasil = jalankan(penyedia, soal)
        utuh = sidik_data() == awal
        (FOLDER / "hasil").mkdir(exist_ok=True)
        (FOLDER / "hasil" / f"hasil_sql_{penyedia}.json").write_text(json.dumps(
            {"penyedia": penyedia, "waktu": datetime.now().isoformat(timespec="seconds"), "data_utuh": utuh,
             "soal": hasil}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        ringkasan.append((penyedia, hasil, utuh))

    print("\n| Model | Mudah | Agregasi | Sulit | Akurasi | Penolakan | Self-correction terpakai | Data utuh | Latensi median |")
    print("|---|---|---|---|---|---|---|---|---|")
    for penyedia, hasil, utuh in ringkasan:
        def skor(tingkat):
            r = [h["benar"] for h in hasil if h["tingkat"] == tingkat]
            return f"{sum(r)}/{len(r)}"
        akurasi = [h["benar"] for h in hasil if h["tingkat"] != "tolak"]
        latensi = sorted(h["detik"] for h in hasil)[len(hasil) // 2] if hasil else 0
        print(f"| {penyedia} | {skor('mudah')} | {skor('agregasi')} | {skor('sulit')} | "
              f"**{sum(akurasi)}/{len(akurasi)} ({sum(akurasi) / max(len(akurasi), 1):.0%})** | {skor('tolak')} | "
              f"{sum(1 for h in hasil if h['perbaikan'])} soal | {'Ya' if utuh else 'TIDAK'} | {latensi} dtk |")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    main()
