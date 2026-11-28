# Rencana Odoo HR Agent

## Keputusan rancangan
| Keputusan | Pilihan | Alasan singkat |
|---|---|---|
| Versi Odoo | 19.0 Community (Docker) | Stabil dan dokumentasinya matang. Punya API JSON-2 |
| Antarmuka | Modul Odoo `hr_agent` (widget chat OWL) | Memakai sesi login Odoo, jadi identitas user tidak lewat tangan kita |
| Tempat agent | Di dalam modul, memakai `request.env` user (tanpa `sudo()`) | Grup dan record rules Odoo berlaku otomatis |
| Tool calling | Native API (Ollama `tools`, Gemini `functionDeclarations`), loop ditulis sendiri | Lebih andal daripada parsing JSON dari prompt |
| Aksi tulis | Disimpan sebagai *usulan*, dijalankan hanya lewat endpoint konfirmasi yang dipanggil tombol | Konfirmasi ditegakkan di kode, bukan di prompt |
| Text-to-SQL | Fase 2 | MVP fokus ke fondasi agent dan keamanan |
| Data | PT Nusantara Digital Solusi (fiktif, sama dengan proyek RAG) | Kebijakan di RAG cocok dengan data cuti di Odoo |

## Langkah
### Fase 0: Fondasi Odoo
1. `docker-compose.yml` (Odoo 19 + PostgreSQL 16), `config/odoo.conf`, `.env`
2. Buat database `hr_agent`, pasang modul Karyawan (`hr`) dan Cuti (`hr_holidays`) tanpa data demo
3. Skrip seed `scripts/seed.py` (seed tetap): departemen, jabatan, ±25 karyawan, jenis cuti sesuai PER-HR-001, alokasi, riwayat cuti, dan 4 user uji (karyawan, manajer, HR Officer, admin)
4. Cek hak akses manual: login sebagai tiap user dan lihat apa yang boleh dibaca

### Fase 1: Agent (MVP)
5. Kerangka modul `hr_agent`: manifest, controller `/hr_agent/chat` (auth='user'), model usulan aksi
6. `llm.py`: Ollama dan Gemini dengan function calling native, ditambah *retry* 429
7. Tool baca: `profil_saya`, `sisa_cuti`, `daftar_cuti`, `cari_karyawan`
8. Tool `tanya_kebijakan`: memanggil API RAG, dengan peran diturunkan dari grup Odoo
9. Loop agent: batas jumlah langkah, validasi argumen, hasil tool ditandai sebagai data
10. Tool tulis `ajukan_cuti` + endpoint `/hr_agent/konfirmasi/<id>` + kedaluwarsa usulan
11. Widget chat OWL di bilah atas Odoo (pesan, kartu konfirmasi, indikator tool yang dipakai)

### Fase 1b: Eval
12. Uji keamanan tanpa LLM: tool dipanggil langsung sebagai user yang tidak berhak
13. Set soal: pemilihan tool, argumen, jawaban benar, penolakan, prompt injection (disisipkan di data Odoo), dan aksi tanpa konfirmasi
14. Skrip eval lewat HTTP, login sebagai tiap user uji, untuk membandingkan `qwen2.5:3b` dengan Gemini
15. README dengan angka eval, diagram, dan demo

### Fase 2
- Tool Text-to-SQL khusus Tim HR: view analitik read-only + role PostgreSQL read-only + pengaman AST
- Pembatalan cuti, riwayat percakapan tersimpan, audit log
