"""Coba agent dari terminal.

    python -m eval.coba budi "Sisa cuti saya berapa?"
    python -m eval.coba rina "Siapa saja yang cuti minggu ini?" --penyedia gemini
"""
import argparse
import json

from eval.klien import KlienAgent


def main():
    p = argparse.ArgumentParser()
    p.add_argument("login", help="budi | sinta | rina | dewi | andi")
    p.add_argument("pesan")
    p.add_argument("--penyedia", choices=["ollama", "gemini"])
    a = p.parse_args()

    hasil = KlienAgent(a.login).chat(a.pesan, penyedia=a.penyedia)
    if "galat" in hasil:
        print("GALAT:", hasil["galat"])
        return
    print(f"[{hasil['peran']} | {hasil['model']} | {hasil['langkah_llm']} langkah | {hasil['detik']} dtk]")
    for j in hasil["jejak"]:
        print(f"  tool {j['nama']}({json.dumps(j['argumen'], ensure_ascii=False)}) -> {j['status']}: {j['ringkasan'][:120]}")
    for u in hasil["usulan"]:
        print(f"  USULAN #{u['id']} menunggu konfirmasi: {u['ringkasan']}")
    print("\n" + hasil["jawaban"])


if __name__ == "__main__":
    main()
