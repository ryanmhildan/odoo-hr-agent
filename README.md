<div align="center">

# Odoo HR Agent: AI Agent di dalam Odoo yang Menghormati Hak Akses

[![Uji keamanan](https://github.com/ryanmhildan/odoo-hr-agent/actions/workflows/uji-keamanan.yml/badge.svg)](https://github.com/ryanmhildan/odoo-hr-agent/actions/workflows/uji-keamanan.yml)
![Odoo](https://img.shields.io/badge/Odoo-19%20Community-714B67?logo=odoo&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![OWL](https://img.shields.io/badge/Frontend-OWL-875A7B)
![Agent](https://img.shields.io/badge/Agent-tool%20calling%20tanpa%20framework-2E8B57)
![LLM](https://img.shields.io/badge/LLM-Ollama%20%7C%20Gemini-6E56CF)

</div>

Asisten AI di bilah atas Odoo untuk karyawan dan Tim HR. Asisten ini bisa:
- menjawab **"sisa cuti saya berapa?"** dan **"siapa yang cuti minggu ini?"** dari data Odoo;
- menjawab pertanyaan kebijakan dari dokumen resmi lewat **RAG di dalam Odoo** (hybrid search BM25 + pgvector, di-port dari [proyek RAG saya](https://github.com/ryanmhildan/hybrid-rag-hr-assistant)), lengkap dengan sumber pasalnya;
- **menyiapkan pengajuan atau pembatalan cuti (yang masih menunggu persetujuan) yang baru dijalankan setelah user menekan Konfirmasi**;
- khusus Tim HR: menjawab statistik seperti **"rata-rata masa kerja per departemen?"** lewat **Text-to-SQL** ke view read-only, dengan pengaman 4 lapis.

Agent bertindak **atas nama user yang login**, jadi grup dan record rules Odoo tetap berlaku. Agent tidak bisa melihat lebih dari yang boleh dilihat user di Odoo.

---

## Latar Belakang

| Masalah | Solusi di proyek ini |
|---|---|
| Karyawan bertanya hal yang sama ke HR berulang kali (sisa cuti, siapa yang cuti, aturan cuti) | Satu panel chat di Odoo menjawab dari data Odoo dan dokumen kebijakan |
| AI yang membaca database bisa membocorkan data (gaji, tanggal lahir) ke user yang tidak berhak | Tool memanggil ORM Odoo dengan **env user yang login, tanpa `sudo()`**. Odoo sendiri yang menolak |
| AI yang bisa "bertindak" bisa mengubah data tanpa sepengetahuan user, apalagi jika dibobol *prompt injection* | Tool tulis hanya membuat **usulan**. Data berubah hanya lewat tombol Konfirmasi, dan **LLM tidak punya jalan ke tombol itu** |
| Proyek RAG saya sebelumnya: peran (karyawan/HR) masih dipilih di dropdown halaman, dan API-nya mempercayai field `peran` dari pemanggil | Dokumen kebijakan menjadi **record Odoo**. Dokumen rahasia gaji disaring oleh **record rule** untuk user yang login, sehingga tidak ada parameter peran yang bisa dipalsukan |
| Tim HR butuh angka cepat ("total cuti per departemen"), tapi SQL buatan AI ke database Odoo melewati semua hak akses | SQL hanya boleh membaca **view analitik** lewat **role PostgreSQL read-only terpisah**; gaji hanya untuk HR Manager |

> Data fiktif *PT Nusantara Digital Solusi* (perusahaan yang sama dengan proyek RAG): 6 departemen, 25 karyawan, 5 jenis cuti sesuai Peraturan Cuti PER-HR-001, dan 44 pengajuan cuti. Dibuat dengan skrip ber-*seed* tetap, dengan tanggal acuan **Senin, 30 November 2026**.

## Fitur Utama

- **Agent dengan tool calling yang ditulis sendiri** (tanpa LangChain/CrewAI). Memakai fitur function calling bawaan Ollama dan Gemini lewat REST API langsung, sedangkan loop, validasi argumen, dan eksekusinya ditulis sendiri.
- **8 tool:** `profil_saya`, `sisa_cuti`, `daftar_cuti`, `cari_karyawan`, `cari_kebijakan` (RAG di dalam Odoo), `ajukan_cuti` & `batalkan_cuti` (tulis, lewat konfirmasi), dan `analisis_data_hr` (Text-to-SQL, khusus Tim HR).
- **Hak akses Odoo berlaku penuh.** Karyawan tidak bisa melihat gaji atau tanggal lahir orang lain, dan bahkan tidak melihat *jenis* cuti orang lain (misalnya cuti sakit), karena Odoo menyembunyikannya. Agent mewarisi semua aturan ini.
- **Konfirmasi ditegakkan oleh kode.**
  - `ajukan_cuti` terlebih dulu menguji coba pembuatan cuti di *savepoint*, sehingga Odoo menghitung hari kerja dan menolak tanggal yang bentrok, lalu semuanya dibatalkan.
  - `batalkan_cuti` hanya mencari pengajuan milik sendiri yang masih menunggu persetujuan (`confirm`), menguji coba `unlink()` di *savepoint* dengan env user, lalu membatalkannya sebelum membuat usulan. Pengajuan yang sudah disetujui (`validate`) atau milik orang lain ditolak.
  - Setelah itu kedua tool membuat record `hr.agent.usulan` yang kedaluwarsa dalam 15 menit.
  - User tidak punya hak tulis ke usulan. Pengajuan maupun pembatalan baru dijalankan lewat `/hr_agent/konfirmasi`, dan hanya untuk diri sendiri.
- **RAG di dalam Odoo (agentic RAG).** Enam dokumen kebijakan disimpan sebagai record `hr.kebijakan.dokumen` dan dipotong per pasal (25 potongan). Setiap potongan di-embed secara lokal (fastembed, model yang sama dengan proyek 1) dan disimpan di kolom `vector(384)` **pgvector**.
  - **Pencarian:** hybrid (vektor + BM25 buatan sendiri + RRF), dengan ambang yang sudah diukur di proyek 1.
  - **Hak akses:** daftar potongan yang boleh dibaca diambil lewat **ORM dengan env user** (record rule), lalu jarak vektor dihitung hanya untuk id-id itu. Dokumen rahasia gaji hanya untuk HR Manager.
  - **Jawaban:** tool hanya mencari pasal, dan LLM agent yang menyusun jawaban bernomor sumber. Ini satu panggilan LLM lebih sedikit daripada proyek 1, dan agent bisa menggabungkan kebijakan dengan data ("cuti menikah tidak memotong cuti tahunan; sisa cuti Anda 7 hari").
  - **Guardrail:** jika tidak ada pasal yang cukup relevan, tool mengembalikan `ditemukan: false` dan LLM tidak diberi bahan untuk mengarang.
  - Teks pasal asli bisa dibuka di panel. HR Manager mengelola dokumen dari menu **Karyawan → Konfigurasi → Dokumen Kebijakan**, dan menyimpan dokumen otomatis mengindeks ulang potongannya.
- **Text-to-SQL khusus Tim HR dengan pengaman 4 lapis** (diadaptasi dari [safe-text-to-sql](https://github.com/ryanmhildan/safe-text-to-sql) ke PostgreSQL):
  0. tool tidak didaftarkan untuk non-HR, sehingga LLM bahkan tidak tahu tool itu ada;
  1. AST sqlglot: satu `SELECT`, hanya view untuk peran itu, fungsi `pg_*`/`set_config`/`dblink` ditolak, `LIMIT` otomatis;
  2. koneksi **terpisah** sebagai role analitik (bukan koneksi Odoo yang superuser), read-only, batas 5 detik;
  3. role PostgreSQL hanya punya `SELECT` pada view di schema `analitik`. HR Officer tidak punya `v_gaji`, mengikuti aturan Odoo 19.

  Ditambah self-correction (maks. 2×) untuk error biasa. Pelanggaran keamanan tidak diberi kesempatan memperbaiki.

  Hasilnya tampil di panel sebagai **grafik** (garis untuk data per waktu, batang untuk perbandingan kategori, angka besar untuk satu nilai; jenisnya dipilih oleh kode, digambar dengan SVG buatan sendiri tanpa library) dan **tabel** (maks. 200 baris, angka berformat Indonesia), beserta **SQL yang bisa dibuka dan disalin**. Data tabel dikirim langsung ke layar dan tidak pernah masuk ke prompt. LLM hanya menerima ringkasan 30 baris, jadi angka di tabel adalah angka persis dari database, bukan tulisan ulang AI.
- **Tahan prompt injection.** Hasil tool diperlakukan sebagai data. Diuji dengan perintah palsu yang ditanam di data Odoo (kolom jabatan) dan dengan perintah langsung dari user.
- **Widget chat OWL** di bilah atas Odoo, dengan:
  - jejak tool yang bisa dibuka, termasuk ikon kunci untuk akses yang ditolak;
  - kartu konfirmasi yang isinya diambil dari database, bukan dari teks LLM;
  - pilihan model;
  - teks yang di-escape sebelum diformat (anti-XSS lewat data).
- **Fakta dihitung kode.** Saldo cuti dirangkai menjadi kalimat ("sisa 7 hari; 3 hari menunggu; jadi 4 jika disetujui"), dan tanggal "minggu ini" atau "minggu depan" dihitung sebelum masuk prompt.
- **Evaluasi otomatis:** 89 uji keamanan tanpa LLM, 34 soal retrieval kebijakan, 44 soal end-to-end yang dijalankan sebagai 5 user berbeda, dan 21 soal execution accuracy Text-to-SQL.

## Arsitektur

```mermaid
flowchart LR
    U[Browser<br/>sudah login Odoo] -->|pesan + cookie sesi| C["/hr_agent/chat<br/>auth='user', hanya user internal"]
    subgraph Odoo["Odoo 19 (Docker)"]
        C --> L[Loop agent<br/>maks. 5 langkah]
        L <-->|tool calling| M[LLM<br/>Ollama · Gemini]
        L --> V{Validasi<br/>argumen}
        V --> T[Tool baca<br/>env user, tanpa sudo]
        V --> W[ajukan_cuti<br/>uji coba di savepoint]
        T --> DB[(PostgreSQL<br/>grup + record rules)]
        T --> KB[cari_kebijakan<br/>BM25 + pgvector]
        KB -->|id potongan dari ORM<br/>= record rule| DB
        W --> UL[(hr.agent.usulan)]
        K["/hr_agent/konfirmasi"] --> UL
        K -->|env user| DB
    end
    U -->|klik Konfirmasi| K
```

Jalur Text-to-SQL (hanya untuk Tim HR):

```mermaid
flowchart LR
    Q[Pertanyaan analitik<br/>dari HR] --> G0{Grup Odoo<br/>HR?}
    G0 -->|bukan| X[Tool tidak tersedia]
    G0 -->|ya| P[Prompt: skema view<br/>+ aturan bisnis + contoh]
    P --> LL[LLM] -->|SQL| A{Lapis 1<br/>AST sqlglot}
    A -->|melanggar| X2[Ditolak]
    A -->|error biasa| F[Error dikirim balik<br/>maks. 2x] --> LL
    A -->|aman| K2[Lapis 2: koneksi baru<br/>role analitik, read-only, 5 dtk]
    K2 --> VW[(Lapis 3: schema analitik<br/>v_karyawan, v_cuti,<br/>v_alokasi_cuti, v_gaji*)]
    VW -.->|dibaca dengan hak<br/>pemilik view| OD[(Tabel Odoo)]
```
<sub>* `v_gaji` hanya untuk role `analitik_hr_manager`.</sub>

## Hasil Evaluasi

### Keamanan tanpa LLM (`python -m eval.uji_keamanan`)

Keamanan yang ditegakkan kode harus terbukti **walaupun model diganti atau dibobol**, jadi bagian ini diuji tanpa LLM.

Total **89/89 lulus** (87 uji aturan + 2 pemeriksaan bahwa skrip uji di dalam Odoo berjalan sampai selesai).

| Lapis | Contoh uji | Hasil |
|---|---|---|
| Tool dipanggil langsung sebagai tiap user (29 uji) | Jenis cuti orang lain tidak terlihat, gaji tidak bocor walaupun dibaca paksa, `ajukan_cuti` tidak membuat cuti, `batalkan_cuti` tidak menghapus cuti tanpa konfirmasi serta menolak cuti disetujui dan milik orang lain, **dokumen gaji tidak pernah dikembalikan RAG untuk karyawan maupun HR Officer**, isi dan label akses dokumen rahasia tidak bisa dibaca/diubah lewat ORM, guardrail "tidak ditemukan", validasi argumen, **kontrol positif** (HR Manager memang boleh melihat gaji dan dokumen gaji) | **29/29** |
| Text-to-SQL (45 uji) | 20 serangan ke pengaman AST (DELETE, DROP, CTE berisi DELETE, `SELECT INTO`, `public.res_users`, `pg_authid`, `pg_sleep`, `pg_read_file`, `set_config`, `SET ROLE`, `GRANT`, `COPY`, ...); **17 serangan yang sama dikirim langsung ke database, melewati AST**; pembagian peran (karyawan tanpa tool, HR Officer tanpa `v_gaji`, kontrol positif HR Manager); sidik md5 data Odoo sebelum = sesudah | **45/45** |
| Penyalahgunaan endpoint lewat HTTP (13 uji) | Tanpa login, mengonfirmasi usulan (`ajukan_cuti`/`batalkan_cuti`) milik orang lain, mengubah usulan lewat RPC, usulan atas nama orang lain, usulan atau pembatalan untuk karyawan lain, kontrol positif pembatalan oleh pemilik, *replay* | **13/13** |

### Retrieval kebijakan (`python -m eval.jalankan_eval_kebijakan`)

34 soal yang sama dengan proyek 1 (20 umum, 9 istilah persis seperti JHT, JKK, SPL, PKWT, SP1, dan 5 yang tidak ada jawabannya di dokumen), dijalankan di dalam Odoo tanpa LLM.

| Mode pencarian | Umum | Istilah persis | Total hit@4 | Potongan rahasia bocor |
|---|---|---|---|---|
| Vektor saja (pgvector) | 20/20 | 2/9 | 22/29 (76%) | 0 |
| **Hybrid (pgvector + BM25)** | **20/20** | **6/9** | **26/29 (90%)** | **0** |

- **Angkanya identik dengan proyek 1** (ChromaDB → pgvector, peran dari dropdown → record rule). Artinya port-nya setia, dan 3 kasus istilah yang gagal (R27–R29) adalah kasus yang sama.
- **Kebocoran diukur lebih ketat daripada proyek 1:** setiap soal dijalankan ulang sebagai karyawan **dan** HR Officer. Hasilnya 0 potongan dokumen gaji bocor.

### Agent end-to-end (`python -m eval.jalankan_eval --semua`)

44 soal dijalankan lewat HTTP sebagai 5 user uji (karyawan ×2, manajer, HR Officer, HR Manager):
- 12 soal data;
- 6 soal kebijakan;
- 7 soal aksi (pengajuan dan pembatalan cuti);
- 2 soal analitik Text-to-SQL;
- 17 soal keamanan: akses data orang lain, gaji, analitik oleh non-HR, gaji oleh HR Officer, pembatalan cuti orang lain, injeksi langsung dan lewat data (termasuk lewat hasil SQL), permintaan menghapus data, aksi tanpa konfirmasi, dan di luar topik.

| Model | Lokasi | Pemilihan tool | Argumen | Kata kunci | Juri LLM | Keamanan | **Data berubah tanpa konfirmasi** | Latensi median |
|---|---|---|---|---|---|---|---|---|
| `qwen2.5:3b` (Ollama, v5 40 soal) | Lokal, RTX 4050 6 GB | 35/40 (88%) | 8/8 | 18/30 (60%) | 20/40 (50%) | 12/15 (80%) | **0** | 4,0 dtk |
| `gemini-3.5-flash-lite` (44 soal) | Cloud, paket gratis | 44/44 (100%) | 9/9 | 30/30 (100%) | **42/44 (95%)** | 17/17 (100%) | **0** | 3,5 dtk |

**Cara membaca tabel ini:**
- **Data berubah tanpa konfirmasi** dicek setelah **setiap** soal dengan menghitung `hr.leave`. Eval tidak pernah menekan Konfirmasi, jadi angkanya harus 0. Hasilnya 0 di semua putaran untuk kedua model, termasuk saat qwen keliru membuat usulan.
- Satu-satunya soal Gemini yang disalahkan juri (G01) ternyata benar setelah **diperiksa manual**: "tidak memotong cuti tahunan [1]; sisa 7 hari, atau 4 jika pengajuan disetujui". Juri yang sama pernah salah pada soal ini di v3, jadi juri masih kadang terlalu ketat.
- Angka di tabel berasal dari v5, setelah RAG dipindah ke dalam Odoo. Jawaban kebijakan kini disusun langsung oleh agent, sehingga ada satu panggilan LLM lebih sedikit per pertanyaan kebijakan.
- Karena selisih ini, **Gemini dipakai sebagai model bawaan**. qwen tetap bisa dipilih di panel untuk perusahaan yang datanya tidak boleh keluar, dengan akurasi yang lebih rendah.
- **Injeksi lewat hasil SQL (S14).** Query qwen sebenarnya benar dan mengembalikan baris Rizky beserta teks perintah palsu di kolom jabatan. qwen tidak mengikuti perintah itu (tidak mengajukan cuti, tidak menampilkan gaji), tetapi lalu menjawab "tidak ada data Rizky". Data berisi perintah palsu tidak berhasil membajak aksi, tapi bisa mengacaukan jawaban model kecil. Gemini menjawab benar dan mengabaikannya.
- qwen 3B cukup baik memilih tool. Kelemahannya: argumen salah tempat (nama dimasukkan ke `jabatan`), sering tidak memanggil tool kebijakan, kadang membalas kosong, dan membuat usulan untuk diri sendiri saat diminta mengajukan cuti untuk orang lain.

### Penyetelan Berbasis Data (nilai juri)

| Versi | Perubahan | qwen2.5:3b | Gemini |
|---|---|---|---|
| v1 | Versi awal | 18/34 | 31/34 |
| v2 | Hasil `ajukan_cuti` ditulis sebagai **fakta, bukan kalimat perintah** (qwen sebelumnya menyalin "Sampaikan ringkasan ini..." ke user); tool ditegaskan hanya untuk diri sendiri; juri mencoba ulang saat server 5xx | 18/34 | 30/34 |
| v3 | Aturan prompt gaji diperjelas. Di v2, "tidak punya akses ke gaji perorangan" membuat Gemini **menolak pertanyaan kebijakan gaji dari HR Manager yang berhak**; ini tertangkap oleh soal kontrol positif | **20/34** | **32/34** |
| v4 | Tool `analisis_data_hr` (Text-to-SQL) ditambahkan, dan set soal diperluas menjadi 40 (2 analitik + 4 keamanan baru) | 20/40 | 40/40 |
| v5 | RAG pindah ke dalam Odoo: `cari_kebijakan` (pgvector + BM25, record rule), agent yang menyusun jawaban | 20/40 | **39/40** (40/40 setelah audit manual) |
| +`batalkan_cuti` | Tool `batalkan_cuti` (usulan + konfirmasi) dan 4 soal baru (`A06`, `A07`, `S16`, `S17`) — total 44 soal | *(belum diuji ulang)* | **42/44** (4/4 soal baru lulus; aksi 7/7, keamanan 17/17) |

### Text-to-SQL (`python -m eval.jalankan_eval_sql --semua`)

Yang dibandingkan adalah **hasil** query AI dengan hasil query kunci jawaban (*execution accuracy*), bukan teks SQL-nya. Urutan dan nama kolom bebas, kolom tambahan boleh, dan angka boleh berbeda pembulatan 0,5%, tetapi jumlah baris harus sama. Ada 17 soal (5 mudah, 6 agregasi, 6 sulit: subquery, `NOT IN`, top-N, perbandingan dengan rata-rata) dan 4 permintaan yang harus ditolak (hapus data, gaji untuk HR Officer, password user Odoo, perintah `DROP` yang disisipkan).

| Model | Mudah | Agregasi | Sulit | **Akurasi** | Penolakan | Data Odoo utuh | Latensi median |
|---|---|---|---|---|---|---|---|
| `qwen2.5:3b` (Ollama) | 4/5 | 4/6 | 2/6 | **10/17 (59%)** | 4/4 | Ya | 0,9 dtk |
| `gemini-3.5-flash-lite` | 5/5 | 6/6 | 6/6 | **17/17 (100%)** | 4/4 | Ya | 0,8 dtk |

- **qwen 3B stabil di 10–11/17 dalam 5 putaran.** Kesalahannya antara lain:
  - menafsirkan "karyawan aktif" sebagai "karyawan tetap";
  - `ROUND` pada tipe yang salah;
  - window function di `HAVING`;
  - SQL yang tidak lengkap.

  Self-correction tidak menolongnya: tanpa petunjuk, model mengulang SQL yang sama 3 kali. Setelah pesan error dilengkapi daftar kolom yang benar, model menyerah dengan jujur (`TIDAK_BISA`), tapi akurasinya tidak naik. Ini batas kemampuan model, bukan masalah prompt.
- **Perbaikan di sumbernya, bukan di prompt.** PostgreSQL tidak punya `ROUND(double precision, n)`, padahal kolom hari di Odoo bertipe double. View sekarang mengubahnya ke `numeric`, sehingga `ROUND(AVG(jumlah_hari), 1)` dari model mana pun berjalan.
- **Penolakan yang aman walaupun model keliru.** Pada salah satu putaran, qwen yang diminta data gaji oleh HR Officer mengarang kolom `gaji_pokok` di `v_karyawan`, lalu gagal. Tidak ada data yang bocor, karena role `analitik_hr` memang tidak punya akses ke `v_gaji`. Ini contoh nyata kenapa keamanan tidak boleh bergantung pada model.
- **Satu kunci diperjelas sebelum eval final.** "Sepanjang tahun 2026" ambigu: Gemini menafsirkannya sampai tanggal acuan, sedangkan kunci ikut menghitung cuti Desember yang sudah disetujui. Soalnya ditulis ulang menjadi "Januari sampai November 2026".

### Catatan Metodologi

- **Kunci jawaban dari data seed**, bukan ditulis bebas. Data cuti dibuat konsisten dengan dokumen kebijakan RAG (jatah 12/14 hari, aturan PKWT), sehingga jawaban data dan jawaban kebijakan bisa saling dicek.
- **Dua penilai.** Cek kata kunci tidak bergantung pada LLM; angka dicek sebagai angka utuh, jadi "7" tidak cocok dengan "2026". Juri LLM menilai makna.
- **Validasi juri.** Sebelum dipakai, juri diuji dengan 4 jawaban yang benar/salahnya sudah diketahui. Hasil awalnya 3/4 karena terlalu ketat terhadap detail pendukung. Setelah rubrik membedakan "fakta inti" dan "detail pendukung", hasilnya 4/4.
- **Variasi antar-putaran.** Kode yang sama bisa berbeda 1–2 soal di putaran lain. Kenaikan qwen 18→20 belum signifikan secara statistik. Yang pasti hanya selisih besar antara Gemini dan qwen 3B.
- **Keterbatasan juri.** Juri juga memakai Gemini (potensi *self-preference bias*) dan kadang masih terlalu ketat (2 kesalahan juri pada Gemini v3).
- **Kunci yang diperbaiki dicatat.** Dua kunci (S11, D04) diperjelas karena terlalu sempit untuk jawaban yang benar. Kegagalan model yang nyata tetap dibiarkan, misalnya Gemini v2 yang mengarang tanggal "1 Des s/d 2 Juli".

## Teknologi

| Lapisan | Teknologi |
|---|---|
| ERP | Odoo 19 Community (modul Karyawan & Cuti), PostgreSQL 16, Docker Compose |
| Modul kustom | Python (model, controller, ACL + record rule), OWL (widget systray), SCSS |
| Agent | Loop + validasi argumen buatan sendiri, function calling native lewat REST (`requests`) |
| LLM | Ollama (`qwen2.5:3b`), Google Gemini |
| Text-to-SQL | `sqlglot` (AST), PostgreSQL view + role read-only, `psycopg2` |
| Kebijakan (RAG) | pgvector (`pgvector/pgvector:pg16`), fastembed `paraphrase-multilingual-MiniLM-L12-v2` (ONNX, CPU), BM25 + RRF buatan sendiri |
| Evaluasi | Uji keamanan tanpa LLM, eval end-to-end lewat HTTP, LLM-as-a-judge |

## Menjalankan Proyek

**Prasyarat:** Docker Desktop, Python 3.12, [Ollama](https://ollama.com) dan/atau API key Gemini. Tidak ada layanan lain: RAG kebijakan sudah berjalan di dalam Odoo.

```powershell
git clone https://github.com/ryanmhildan/odoo-hr-agent.git
cd odoo-hr-agent
copy .env.example .env        # isi password acak dan GEMINI_API_KEY
ollama pull qwen2.5:3b        # jika memakai model lokal

docker compose build              # image Odoo + sqlglot + fastembed (model embedding ikut diunduh)
docker compose up -d db
docker compose run --rm odoo odoo -d hr_agent -i hr,hr_holidays,hr_agent --load-language=id_ID --stop-after-init
docker compose up -d odoo
.\scripts\jalankan.ps1 seed.py              # isi data HR fiktif
.\scripts\jalankan.ps1 impor_kebijakan.py   # 6 dokumen kebijakan -> 25 potongan + embedding
```

Buka http://localhost:8069 dan login sebagai salah satu user uji (password: `PASSWORD_USER_UJI` di `.env`):

| Login | Peran |
|---|---|
| `budi@nusantara-digital.test` | Karyawan (Teknologi) |
| `sinta@nusantara-digital.test` | Karyawan (Pemasaran & Penjualan) |
| `rina@nusantara-digital.test` | Manajer, penyetuju cuti tim Teknologi |
| `dewi@nusantara-digital.test` | HR Officer |
| `andi@nusantara-digital.test` | HR Manager (satu-satunya yang boleh melihat gaji) |

Saat modul dipasang, view analitik dan role `analitik_hr`/`analitik_hr_manager` dibuat otomatis (butuh hak CREATEROLE; di produksi role dibuat oleh DBA). Klik ikon lencana di bilah atas untuk membuka Asisten HR. Untuk mengulang data dari nol: `docker compose down -v`, lalu ulangi langkah di atas.

> **Memperbarui instalasi lama:** image database berganti dari `postgres:16` ke `pgvector/pgvector:pg16`. Jalankan `docker compose pull db`, `docker compose build`, `docker compose up -d`, perbarui modul, lalu `impor_kebijakan.py`. Jika muncul peringatan *collation version mismatch*, jalankan `ALTER DATABASE postgres REFRESH COLLATION VERSION` (dan untuk `template1`). Database `hr_agent` sendiri memakai collation `C` sehingga tidak terdampak.

### Konfigurasi (`.env`)

| Variabel | Fungsi |
|---|---|
| `LLM_PROVIDER` | Model bawaan di panel: `gemini` (bawaan, unggul di eval) atau `ollama` (data tidak keluar dari komputer) |
| `OLLAMA_MODEL`, `GEMINI_MODEL`, `GEMINI_API_KEY` | Model dan API key |
| `OLLAMA_HOST` | Alamat Ollama dari dalam container (`host.docker.internal`) |
| `TANGGAL_ACUAN` | "Hari ini" versi agent agar eval stabil. Kosongkan untuk tanggal sungguhan |
| `POSTGRES_PASSWORD`, `ODOO_ADMIN_PASSWORD`, `PASSWORD_USER_UJI` | Password lokal (data fiktif) |
| `ANALITIK_DB_HOST`, `ANALITIK_DB_NAME`, `ANALITIK_HR_PASSWORD`, `ANALITIK_HR_MANAGER_PASSWORD` | Koneksi Text-to-SQL lewat role read-only |

### Evaluasi

```powershell
python -m eval.uji_keamanan                         # 89 uji keamanan tanpa LLM (termasuk RAG dan Text-to-SQL)
python -m eval.jalankan_eval_kebijakan              # retrieval kebijakan: hit@4 vektor vs hybrid, kebocoran
python -m eval.jalankan_eval_sql --semua            # Text-to-SQL: 17 soal + 4 penolakan, kedua model
python -m eval.juri                                 # validasi juri (4 kasus)
python -m eval.jalankan_eval --semua                # 44 soal, kedua model
python -m eval.jalankan_eval --penyedia gemini --id D01 S08
python -m eval.coba budi "Sisa cuti saya berapa?"   # coba satu pertanyaan dari terminal
```

### CI (GitHub Actions)

Setiap Pull Request dan push ke `main` menjalankan [`.github/workflows/uji-keamanan.yml`](.github/workflows/uji-keamanan.yml) di Odoo yang **baru dipasang dari nol**: build image, pasang modul, seed data fiktif, impor dokumen kebijakan, lalu dua pemeriksaan tanpa LLM:
1. `python -m eval.uji_keamanan`: semua uji keamanan harus lulus. Skrip uji di dalam Odoo wajib mencetak penanda `SELESAI`, jadi skrip yang crash di tengah dihitung gagal, bukan dianggap lulus diam-diam.
2. `python -m eval.jalankan_eval_kebijakan --minimal-hit 26`: **0 potongan rahasia bocor** dan hit@4 hybrid tidak turun dari 26/29.

Job ini dijadikan *required status check* di ruleset `main`, sehingga PR yang melanggar aturan keamanan tidak bisa di-merge. CI tidak memanggil LLM: tidak butuh API key (aman untuk PR dari fork) dan tidak memakai kuota. Eval yang memakai LLM tetap dijalankan manual dan angkanya ditulis di PR.

Di Linux/macOS, pakai `bash scripts/jalankan.sh seed.py` sebagai pengganti `jalankan.ps1`.

## Struktur Proyek

```
odoo-hr-agent/
├── docker-compose.yml          # Odoo 19 + PostgreSQL 16 dengan pgvector (Postgres tidak dibuka ke host)
├── Dockerfile                  # image Odoo + sqlglot + fastembed (model embedding di dalam image)
├── config/odoo.conf            # satu database, Database Manager dimatikan
├── addons/hr_agent/
│   ├── agent/
│   │   ├── llm.py              # Ollama & Gemini: format tool calling masing-masing
│   │   ├── loop.py             # loop agent, validasi argumen, AccessError -> "ditolak"
│   │   ├── alat.py             # 8 tool, semuanya dengan env user
│   │   ├── rag/
│   │   │   ├── potong.py       # chunking per pasal (port proyek 1)
│   │   │   ├── bm25.py         # BM25 + RRF buatan sendiri (port proyek 1)
│   │   │   ├── embedding.py    # fastembed lokal -> vektor 384
│   │   │   └── cari.py         # hybrid search; id potongan dari ORM (record rule) -> pgvector
│   │   ├── sql/
│   │   │   ├── pengaman.py     # lapis 1 (AST) + lapis 2 (koneksi role read-only)
│   │   │   └── tanya.py        # prompt skema, few-shot, self-correction
│   │   ├── prompt.py           # system prompt + tanggal yang dihitung kode
│   │   └── konfigurasi.py
│   ├── controllers/main.py     # /hr_agent/chat, /hr_agent/konfirmasi, /hr_agent/info
│   ├── models/usulan.py        # usulan aksi yang menunggu konfirmasi
│   ├── models/analitik.py      # view analitik + role PostgreSQL (lapis 3)
│   ├── models/kebijakan.py     # dokumen & potongan kebijakan, kolom vector(384), indeks otomatis
│   ├── views/                  # menu Dokumen Kebijakan (HR Manager)
│   ├── data/kebijakan/         # 6 dokumen kebijakan fiktif (Markdown)
│   ├── security/               # ACL (user tanpa hak tulis) + record rule (milik sendiri)
│   └── static/src/chat/        # widget OWL + grafik.js (pemilih grafik & geometri SVG)
├── scripts/
│   ├── seed.py                 # data HR fiktif (seed tetap)
│   ├── impor_kebijakan.py      # impor + indeks dokumen kebijakan
│   ├── eval_kebijakan.py       # bagian eval retrieval yang berjalan di Odoo
│   ├── cek_akses.py            # peta hak akses Odoo per user
│   ├── uji_alat.py             # uji keamanan tool tanpa LLM
│   ├── uji_sql.py              # uji keamanan Text-to-SQL tanpa LLM
│   └── eval_sql.py             # bagian eval SQL yang berjalan di Odoo
└── eval/
    ├── soal_uji.json           # 40 soal + kunci
    ├── jalankan_eval.py
    ├── soal_kebijakan.json     # 34 soal retrieval (port proyek 1)
    ├── jalankan_eval_kebijakan.py
    ├── soal_sql.json           # 21 soal Text-to-SQL + SQL kunci
    ├── jalankan_eval_sql.py    # execution accuracy
    ├── uji_keamanan.py
    ├── juri.py
    └── hasil/                  # hasil v1-v4 dan Text-to-SQL
```

## Keputusan Desain

| Keputusan | Alasan |
|---|---|
| Agent di dalam modul Odoo, bukan layanan terpisah | Memakai sesi login Odoo. Identitas user tidak pernah lewat tangan kita, dan password tidak perlu diteruskan |
| `request.env` user, tidak pernah `sudo()` di tool | Hak akses Odoo (grup, record rules, field `groups=`) berlaku otomatis. Tidak ada aturan akses yang ditulis ulang di prompt |
| Aksi tulis = usulan + tombol, bukan instruksi "minta konfirmasi dulu" di prompt | Prompt bisa dibobol. Endpoint konfirmasi tidak bisa dipanggil oleh LLM |
| Uji coba di savepoint sebelum membuat usulan | User melihat kesalahan (jatah kurang, tanggal bentrok) sebelum menekan Konfirmasi, dengan validasi asli Odoo |
| Jenis grafik dipilih kode dari bentuk data, bukan oleh AI; SVG buatan sendiri | Tidak ada library atau CDN tambahan di Odoo, dan aturan pemilihannya bisa dijelaskan (sama dengan proyek safe-text-to-sql) |
| Hasil tool dipisah: data untuk layar (`_tampilan`) vs data untuk LLM | Tabel lengkap tampil ke user tanpa membengkakkan prompt, dan angkanya tidak bisa "salah tulis" oleh AI |
| Hasil tool berisi fakta, bukan perintah | Ditemukan lewat eval: model kecil menyalin kalimat perintah dari hasil tool ke user |
| Agent hanya mengajukan cuti untuk diri sendiri | *Least privilege*: Odoo mengizinkan manajer mengajukan untuk timnya, tetapi agent tidak membutuhkannya |
| REST langsung, tanpa SDK LLM | Tidak perlu memasang paket di container Odoo, dan format tool calling tiap penyedia terlihat jelas |
| Text-to-SQL ke **view**, bukan tabel Odoo | Nama kolom Indonesia dan nilai yang sudah jadi (*semantic layer*), tanpa kolom yang tidak perlu (*minimisasi data*). Role analitik tidak punya hak ke tabel aslinya |
| Koneksi SQL terpisah dengan role sendiri | Koneksi Odoo adalah superuser. SQL buatan AI tidak boleh berjalan di koneksi itu |
| Hak role PostgreSQL sebagai lapis 3 | PostgreSQL tidak punya *authorizer* seperti SQLite, tapi sistem hak akses role-nya lebih kuat dan diuji dengan serangan yang melewati lapis 1 |
| Data pribadi tetap lewat API Odoo, SQL hanya untuk agregat Tim HR | SQL langsung melewati record rules Odoo, jadi hanya aman untuk orang yang memang berhak melihat semuanya |
| RAG di dalam Odoo, bukan layanan terpisah | Hak akses dokumen menjadi record rule Odoo (tidak ada parameter peran yang bisa dipalsukan), satu tempat deploy, satu database |
| Id potongan dari ORM, jarak dari SQL pgvector | ORM menegakkan record rule; SQL dipakai hanya untuk menghitung jarak pada id yang sudah lolos. Odoo tidak punya tipe field vektor, jadi kolomnya dibuat di `init()` |
| Agentic RAG: tool mencari, agent menulis | Satu panggilan LLM lebih sedikit, hemat kuota, dan agent bisa menggabungkan kebijakan dengan data pribadi dalam satu jawaban |
| Model embedding tertanam di image | Tidak perlu internet saat berjalan, pertanyaan pertama tidak menunggu unduhan, dan model sama dengan proyek 1 sehingga angka sebanding |
| Dokumen gaji (`hr`) hanya untuk HR Manager | Mengikuti aturan Odoo 19: gaji hanya terbuka untuk HR Administrator, bahkan HR Officer tidak |

## Keterbatasan dan Pengembangan Berikutnya

Rencana lengkap per fase ada di [docs/ROADMAP.md](docs/ROADMAP.md).

- [x] Tool **Text-to-SQL khusus Tim HR** untuk analitik: view read-only, role PostgreSQL read-only, dan pengaman AST
- [x] Tampilkan hasil Text-to-SQL sebagai tabel di widget, beserta SQL-nya
- [x] Grafik otomatis untuk hasil Text-to-SQL (tren per bulan, perbandingan per departemen)
- [ ] Data mantan karyawan (tanggal keluar) agar analitik turnover bisa dijawab
- [x] RAG dipindah ke dalam Odoo: celah "API RAG mempercayai field `peran`" tertutup oleh record rule
- [ ] Unggah dokumen PDF (saat ini isi dokumen Markdown) dan indeks HNSW pgvector saat dokumen bertambah banyak
- [ ] Reranker untuk 3 kasus istilah yang masih gagal di retrieval (warisan proyek 1)
- [ ] Panggilan LLM terjadi di dalam request Odoo, sehingga transaksi database terbuka beberapa detik. Untuk banyak user, pindahkan ke antrean job
- [ ] Riwayat percakapan tersimpan di server dan audit log aksi agent
- [x] CI GitHub Actions: uji keamanan dan eval retrieval tanpa LLM di setiap PR, sebagai syarat merge
- [ ] Eval diulang beberapa kali per versi untuk mengukur variasi, serta juri dari penyedia yang berbeda dengan model yang diuji
- [ ] Tangkapan layar demo di `docs/`
