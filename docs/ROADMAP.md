# Roadmap Odoo HR Agent

Tujuan jangka panjang: **satu modul Odoo yang bisa dipasang perusahaan** untuk layanan mandiri karyawan, persetujuan manajer, dan analitik Tim HR, dengan keamanan yang dibuktikan lewat eval.

Status: ✅ selesai · 🚧 sedang dikerjakan · ⬜ belum

Kolom **PJ** (penanggung jawab) diisi nama saat tugas diambil, supaya tidak ada dua orang yang mengerjakan hal yang sama. Alur kerjanya ada di [CONTRIBUTING.md](../CONTRIBUTING.md).

## Syarat selesai (berlaku untuk setiap fitur)

Sebuah fitur baru dianggap selesai jika:
1. Tool memakai env user yang login (tanpa `sudo()` untuk data bisnis). Aksi tulis lewat usulan + Konfirmasi.
2. Ada soal eval baru di `eval/soal_uji.json`, termasuk minimal satu kasus penolakan atau akses yang tidak berhak, dan satu kontrol positif.
3. Ada uji tanpa LLM di `scripts/uji_alat.py` atau `eval/uji_keamanan.py` untuk aturan keamanannya.
4. Angka eval sebelum dan sesudah ditulis di PR, lalu di README jika berubah.
5. Penjelasannya ditambahkan ke README (fitur dan keputusan desain).

---

## Fase 0–1b: Fondasi, agent, dan eval ✅

| Item | Status |
|---|---|
| Odoo 19 + PostgreSQL lewat Docker Compose, data HR fiktif ber-seed tetap | ✅ |
| Loop agent tanpa framework, Ollama + Gemini, 6 tool | ✅ |
| Konfirmasi aksi tulis lewat `hr.agent.usulan` | ✅ |
| Widget chat OWL di bilah atas Odoo | ✅ |
| 24 uji keamanan tanpa LLM, 34 soal eval end-to-end v1–v3 | ✅ |
| Proteksi branch `main`, panduan kolaborasi | ✅ |

## Fase 2: Melengkapi fitur inti HR

| Item | Untuk | Tingkat | PJ | Status |
|---|---|---|---|---|
| **Text-to-SQL khusus Tim HR**: view analitik read-only di PostgreSQL, role database read-only, pengaman AST (sqlglot), hanya untuk grup HR. Contoh: "tren cuti per departemen", "rata-rata masa kerja" | HR | Sulit | ryanmhildan | ✅ |
| `batalkan_cuti`: membatalkan pengajuan sendiri (menarik yang belum diputuskan, membatalkan yang sudah disetujui dan belum dimulai), lewat usulan + Konfirmasi | Karyawan | Sedang | ryanmhildan | ✅ |
| Persetujuan manajer: "cuti tim yang menunggu persetujuan saya", lalu setujui/tolak lewat kartu Konfirmasi | Manajer | Sedang–sulit | ryanmhildan | ✅ |
| Audit log: siapa bertanya apa, tool yang dipanggil dan statusnya, usulan yang dikonfirmasi atau dibatalkan. Hanya terbaca HR Manager | HR, auditor | Sedang | | ⬜ |
| Pengingat cuti hangus: sisa carry-over yang harus dipakai sebelum 31 Maret | Karyawan | Mudah | | ⬜ |
| CI GitHub Actions: Odoo + seed + `eval.uji_keamanan` + eval retrieval di setiap PR, dijadikan *required status check* | Tim | Sedang | ryanmhildan | ✅ |
| Eval diulang N kali per versi (rata-rata dan rentang), dan juri dari penyedia yang berbeda dengan model yang diuji | Tim | Mudah | | ⬜ |
| Riwayat chat tidak hilang saat halaman dimuat ulang; tangkapan layar demo di `docs/` | Karyawan | Mudah | | ⬜ |
| Hasil Text-to-SQL tampil sebagai tabel di widget beserta SQL-nya | HR | Mudah | ryanmhildan | ✅ |
| Grafik otomatis untuk hasil Text-to-SQL | HR | Mudah | ryanmhildan | ✅ |
| Data mantan karyawan (tanggal keluar) untuk analitik turnover | HR | Sedang | | ⬜ |

## Fase 3: Menyatukan menjadi satu modul yang siap dipasang

Setelah fase ini, perusahaan cukup memasang modulnya, tanpa layanan terpisah dan tanpa `.env`.

| Item | Alasan | Tingkat | PJ | Status |
|---|---|---|---|---|
| **RAG kebijakan dipindah ke dalam Odoo**: dokumen kebijakan sebagai record Odoo dengan hak akses, embedding di PostgreSQL yang sama (pgvector), dan BM25 + vektor seperti proyek RAG | Menutup celah "API RAG mempercayai field `peran`"; hak akses dokumen ikut record rules Odoo | Sulit | ryanmhildan | ✅ |
| Halaman **Settings** di Odoo: API key, pilihan model, kuota per user, dan tool yang diaktifkan | Admin perusahaan tidak menyentuh server | Sedang | | ⬜ |
| Panggilan LLM lewat **job antrean** (bukan di dalam request), dengan batas waktu dan status "sedang diproses" di widget | Transaksi database tidak tertahan beberapa detik; tahan banyak user | Sulit | | ⬜ |
| **Kepatuhan UU PDP** (UU 27/2022): mode "model lokal saja", masking data pribadi sebelum dikirim ke LLM cloud, dan catatan persetujuan | Data karyawan tidak keluar tanpa dasar | Sedang | | ⬜ |
| Kuota dan pencatatan pemakaian token per user dan per bulan | Biaya terkendali | Mudah | | ⬜ |
| Multi-company: data dan aturan per perusahaan dalam satu database | Grup usaha dengan beberapa PT | Sedang | | ⬜ |
| Uji Odoo (`TransactionCase`) untuk model usulan dan tool | Standar modul Odoo | Sedang | | ⬜ |

## Fase 4: Memperluas layanan HR

| Item | Modul Odoo | Untuk | PJ | Status |
|---|---|---|---|---|
| Kehadiran: "jam masuk saya bulan ini", "berapa kali saya telat", "siapa di tim yang tidak masuk hari ini" | `hr_attendance` | Karyawan, manajer | | ⬜ |
| Reimburse: foto struk → AI membaca nominal dan tanggal → usulan klaim → Konfirmasi | `hr_expense` | Karyawan | | ⬜ |
| Permintaan dokumen: surat keterangan kerja dan paklaring dibuat otomatis dari template | — | Karyawan | | ⬜ |
| Ubah data pribadi (alamat, rekening) lewat usulan yang disetujui HR | `hr` | Karyawan, HR | | ⬜ |
| Pengingat kepatuhan: kontrak PKWT yang akan habis, karyawan tanpa jatah cuti, kelengkapan BPJS | `hr` | HR | | ⬜ |
| Rekrutmen: ringkasan CV, mencocokkan kandidat dengan lowongan, draf undangan interview | `hr_recruitment` | HR | | ⬜ |
| Draf surat (SP, perpanjangan kontrak, pengumuman). AI hanya menyiapkan draf; HR yang membaca dan mengirim | — | HR | | ⬜ |
| Dashboard topik pertanyaan karyawan, sebagai bahan memperbaiki dokumen kebijakan | — | HR | | ⬜ |
| Hari libur nasional dan cuti bersama diimpor otomatis setiap tahun | `resource` | Semua | | ⬜ |

## Fase 5: Kanal dan jangkauan

| Item | Catatan | PJ | Status |
|---|---|---|---|
| Kanal WhatsApp / Telegram | Tantangan utama: memetakan nomor HP ke user Odoo dengan aman, karena identitas tidak lagi datang dari sesi login. Aksi tulis tetap butuh konfirmasi | | ⬜ |
| Dukungan Odoo 17 dan 18 | Banyak perusahaan di Indonesia belum memakai Odoo 19 | | ⬜ |
| Dukungan Odoo Enterprise (Payroll) | Slip gaji dan rincian potongan untuk karyawan sendiri | | ⬜ |
| Basis pengetahuan regulasi Indonesia (UU Ketenagakerjaan/Cipta Kerja, BPJS, PPh 21, THR) | Dokumen publik; tetap dijawab dengan sumber | | ⬜ |

---

## Pembeda yang dijaga di setiap fase

- **Fokus HR Indonesia**: bahasa, aturan ketenagakerjaan, BPJS, THR.
- **Bisa berjalan dengan model lokal**, untuk perusahaan yang datanya tidak boleh keluar.
- **Keamanan dibuktikan oleh eval**, bukan diklaim. Angkanya dilaporkan di README: 0 perubahan data tanpa konfirmasi, kebocoran akses, dan ketahanan terhadap prompt injection.
