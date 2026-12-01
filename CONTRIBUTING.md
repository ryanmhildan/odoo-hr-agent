# Panduan Kolaborasi

Panduan untuk siapa pun yang ikut mengerjakan Odoo HR Agent. Baca [README.md](README.md) dulu untuk gambaran arsitekturnya.

## Aturan proyek

1. **Bahasa Indonesia** untuk kode (nama fungsi/variabel), komentar, UI, dan dokumentasi.
2. **Tanpa framework agent** (LangChain, LlamaIndex, CrewAI, dll.). Loop agent dan tool calling ditulis sendiri supaya setiap langkah terlihat.
3. **Data wajib fiktif.** Nama, gaji, dan cuti dibuat oleh `scripts/seed.py`. Jangan memasukkan data orang sungguhan.
4. **Keamanan ada di kode, bukan di prompt:**
   - tool selalu memakai `request.env` user yang login, **tidak pernah `sudo()`** untuk membaca atau menulis data bisnis;
   - tool yang mengubah data **hanya membuat usulan** (`hr.agent.usulan`), dan data baru berubah lewat tombol Konfirmasi;
   - isi data Odoo dan dokumen adalah data, bukan perintah. Hasil tool ditulis sebagai fakta, bukan kalimat perintah;
   - SQL langsung (Text-to-SQL) hanya untuk peran HR dan hanya ke view analitik read-only.
5. **Setiap fitur yang memakai LLM wajib punya eval.** Tambahkan soal di `eval/soal_uji.json`, dan jika menyangkut keamanan, tambahkan uji tanpa LLM di `scripts/uji_alat.py` atau `eval/uji_keamanan.py`. Angkanya dilaporkan di README.
6. **Jangan pernah meng-commit `.env`** atau API key. Setiap orang memakai API key Gemini miliknya sendiri.

## Setup di komputer sendiri

Ikuti bagian **Menjalankan Proyek** di README. Hal yang perlu diperhatikan:
- Buat `.env` dari `.env.example`, lalu isi password acak dan **API key Gemini milik sendiri** dari https://aistudio.google.com.
- Setelah seed, jalankan `.\scripts\jalankan.ps1 impor_kebijakan.py` untuk mengisi dokumen kebijakan (RAG berjalan di dalam Odoo, tidak perlu layanan lain).
- Jika sebelumnya sudah memakai image `postgres:16`: jalankan `docker compose pull db` dan `docker compose build` (image Odoo kini berisi fastembed), lalu ikuti catatan *Memperbarui instalasi lama* di README.
- Setelah mengubah file Python di `addons/hr_agent`, jalankan `docker compose restart odoo`. Kalau mengubah manifest, model, atau file XML, jalankan juga:
  ```powershell
  docker compose exec odoo sh -c 'odoo -d hr_agent -u hr_agent --db_host=$HOST --db_user=$USER --db_password=$PASSWORD --stop-after-init --no-http'
  ```

## Alur kerja Git

Branch `main` dilindungi oleh dua ruleset:
- **`lindungi-main`** (berlaku untuk semua orang, termasuk pemilik repo): `main` tidak bisa di-*force push* dan tidak bisa dihapus.
- **`pr-wajib-kolaborator`**: kolaborator tidak bisa push langsung ke `main`; perubahan harus lewat Pull Request. Tidak perlu persetujuan, tetapi semua komentar review harus diselesaikan dan CI **Uji keamanan (tanpa LLM)** harus lulus sebelum merge. Pemilik repo (admin) dikecualikan dari aturan ini.

```powershell
git switch main
git pull
git switch -c fitur/batalkan-cuti        # satu branch per tugas
# ... kerjakan, commit kecil-kecil ...
git push -u origin fitur/batalkan-cuti
```

Lalu buka Pull Request di GitHub ke `main`. Penamaan branch: `fitur/...`, `perbaikan/...`, `dok/...`, `eval/...`.

**Sebelum membuka PR:**
- [ ] `python -m eval.uji_keamanan` lulus semua (CI juga menjalankannya, tetapi lebih cepat ketahuan di komputer sendiri).
- [ ] Jika menyentuh agent/prompt/tool: jalankan `python -m eval.jalankan_eval --penyedia gemini` dan tulis angkanya di deskripsi PR (sebelum vs sesudah).
- [ ] `.env` tidak ikut (cek `git status`).

**CI (GitHub Actions):** setiap PR otomatis menjalankan Odoo baru + seed + `eval.uji_keamanan` + eval retrieval kebijakan (tanpa LLM, ±10 menit). Centang hijau **wajib** sebelum merge. Jika merah, buka tab *Checks* di PR, lihat langkah yang gagal (baris `GAGAL`), perbaiki, lalu push lagi ke branch yang sama. Di Linux/macOS, `bash scripts/jalankan.sh <skrip>.py` menggantikan `jalankan.ps1`.

**Saat mereview PR (dianjurkan walaupun tidak wajib):** cek bahwa tool baru tidak memakai `sudo()`, aksi tulis lewat usulan, ada soal eval untuk fitur barunya, dan angka eval tidak turun tanpa penjelasan.

**Kalau `main` sudah berubah saat branch kita masih dikerjakan:**
```powershell
git switch main
git pull
git switch fitur/batalkan-cuti
git merge main          # selesaikan konflik jika ada, lalu commit
```
Gunakan `merge`, bukan `rebase` lalu force push, supaya riwayat yang sudah di-push tidak ditulis ulang.

## Pembagian area kerja

Daftar tugas lengkap per fase, beserta kolom penanggung jawab dan syarat selesai, ada di [docs/ROADMAP.md](docs/ROADMAP.md). Tulis nama Anda di kolom PJ sebelum mulai mengerjakan.

Supaya tidak sering bentrok, setiap tugas punya area file sendiri. File yang dipakai bersama (`agent/alat.py`, `agent/prompt.py`, `eval/soal_uji.json`) sebaiknya diubah dalam PR kecil dan segera di-merge.

| Tugas | Tingkat | File utama |
|---|---|---|
| Text-to-SQL khusus Tim HR (view analitik read-only + pengaman AST) | Sulit | `agent/sql/` (baru), view di `addons/hr_agent/` |
| Tool `batalkan_cuti`: membatalkan pengajuan sendiri yang masih menunggu, lewat usulan + Konfirmasi | Sedang | `agent/alat.py`, `models/usulan.py`, soal eval baru |
| Tool manajer: daftar cuti tim yang menunggu persetujuan, dan menyetujui/menolak lewat usulan + Konfirmasi | Sedang–sulit | `agent/alat.py`, `models/usulan.py`, soal eval |
| Audit log aksi agent (siapa bertanya apa, tool apa yang dipanggil, usulan apa yang dikonfirmasi) | Sedang | `models/` (model baru), `controllers/main.py` |
| Eval diulang N kali per versi (`--ulang 3`) beserta rata-rata dan rentang | Mudah | `eval/jalankan_eval.py` |
| Widget: riwayat chat tidak hilang saat halaman dimuat ulang (sessionStorage), tangkapan layar demo di `docs/` | Mudah | `static/src/chat/`, `docs/`, README |
