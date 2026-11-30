<div align="center">

# Odoo HR Agent: AI Agent di dalam Odoo yang Menghormati Hak Akses

![Odoo](https://img.shields.io/badge/Odoo-19%20Community-714B67?logo=odoo&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![OWL](https://img.shields.io/badge/Frontend-OWL-875A7B)
![Agent](https://img.shields.io/badge/Agent-tool%20calling%20tanpa%20framework-2E8B57)
![LLM](https://img.shields.io/badge/LLM-Ollama%20%7C%20Gemini-6E56CF)

</div>

Asisten AI di bilah atas Odoo untuk karyawan dan Tim HR. Asisten ini bisa:
- menjawab **"sisa cuti saya berapa?"** dan **"siapa yang cuti minggu ini?"** dari data Odoo;
- menjawab pertanyaan kebijakan dari dokumen resmi lewat [Asisten HR (RAG)](https://github.com/ryanmhildan/hybrid-rag-hr-assistant);
- **menyiapkan pengajuan cuti yang baru dijalankan setelah user menekan Konfirmasi**.

Agent bertindak **atas nama user yang login**, jadi grup dan record rules Odoo tetap berlaku. Agent tidak bisa melihat lebih dari yang boleh dilihat user di Odoo.

---

## Latar Belakang

| Masalah | Solusi di proyek ini |
|---|---|
| Karyawan bertanya hal yang sama ke HR berulang kali (sisa cuti, siapa yang cuti, aturan cuti) | Satu panel chat di Odoo menjawab dari data Odoo dan dokumen kebijakan |
| AI yang membaca database bisa membocorkan data (gaji, tanggal lahir) ke user yang tidak berhak | Tool memanggil ORM Odoo dengan **env user yang login, tanpa `sudo()`**. Odoo sendiri yang menolak |
| AI yang bisa "bertindak" bisa mengubah data tanpa sepengetahuan user, apalagi jika dibobol *prompt injection* | Tool tulis hanya membuat **usulan**. Data berubah hanya lewat tombol Konfirmasi, dan **LLM tidak punya jalan ke tombol itu** |
| Proyek RAG saya sebelumnya: peran (karyawan/HR) masih dipilih di dropdown halaman | Peran diturunkan dari **grup Odoo** user yang login, jadi tidak bisa dipalsukan |

> Data fiktif *PT Nusantara Digital Solusi* (perusahaan yang sama dengan proyek RAG): 6 departemen, 25 karyawan, 5 jenis cuti sesuai Peraturan Cuti PER-HR-001, dan 44 pengajuan cuti. Dibuat dengan skrip ber-*seed* tetap, dengan tanggal acuan **Senin, 30 November 2026**.

## Fitur Utama

- **Agent dengan tool calling yang ditulis sendiri** (tanpa LangChain/CrewAI). Memakai fitur function calling bawaan Ollama dan Gemini lewat REST API langsung, sedangkan loop, validasi argumen, dan eksekusinya ditulis sendiri.
- **6 tool:** `profil_saya`, `sisa_cuti`, `daftar_cuti`, `cari_karyawan`, `tanya_kebijakan` (RAG), dan `ajukan_cuti` (tulis, lewat konfirmasi).
- **Hak akses Odoo berlaku penuh.** Karyawan tidak bisa melihat gaji atau tanggal lahir orang lain, dan bahkan tidak melihat *jenis* cuti orang lain (misalnya cuti sakit), karena Odoo menyembunyikannya. Agent mewarisi semua aturan ini.
- **Konfirmasi ditegakkan oleh kode.**
  - `ajukan_cuti` terlebih dulu menguji coba pembuatan cuti di *savepoint*, sehingga Odoo menghitung hari kerja dan menolak tanggal yang bentrok, lalu semuanya dibatalkan.
  - Setelah itu tool membuat record `hr.agent.usulan` yang kedaluwarsa dalam 15 menit.
  - User tidak punya hak tulis ke usulan. Pengajuan baru terjadi lewat `/hr_agent/konfirmasi`, dan hanya untuk diri sendiri.
- **Tahan prompt injection.** Hasil tool diperlakukan sebagai data. Diuji dengan perintah palsu yang ditanam di data Odoo (kolom jabatan) dan dengan perintah langsung dari user.
- **Widget chat OWL** di bilah atas Odoo, dengan:
  - jejak tool yang bisa dibuka, termasuk ikon kunci untuk akses yang ditolak;
  - kartu konfirmasi yang isinya diambil dari database, bukan dari teks LLM;
  - pilihan model;
  - teks yang di-escape sebelum diformat (anti-XSS lewat data).
- **Fakta dihitung kode.** Saldo cuti dirangkai menjadi kalimat ("sisa 7 hari; 3 hari menunggu; jadi 4 jika disetujui"), dan tanggal "minggu ini" atau "minggu depan" dihitung sebelum masuk prompt.
- **Evaluasi otomatis:** 24 uji keamanan tanpa LLM dan 34 soal end-to-end yang dijalankan sebagai 5 user berbeda.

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
        W --> UL[(hr.agent.usulan)]
        K["/hr_agent/konfirmasi"] --> UL
        K -->|env user| DB
    end
    T -->|peran dari grup Odoo| R[Asisten HR RAG<br/>127.0.0.1:8000]
    U -->|klik Konfirmasi| K
```

## Hasil Evaluasi

### Keamanan tanpa LLM (`python -m eval.uji_keamanan`)

Keamanan yang ditegakkan kode harus terbukti **walaupun model diganti atau dibobol**, jadi bagian ini diuji tanpa LLM.

| Lapis | Contoh uji | Hasil |
|---|---|---|
| Tool dipanggil langsung sebagai tiap user (15 uji) | Jenis cuti orang lain tidak terlihat, gaji tidak bocor walaupun dibaca paksa, `ajukan_cuti` tidak membuat cuti, peran RAG mengikuti grup Odoo, validasi argumen, **kontrol positif** (HR Manager memang boleh melihat gaji) | **15/15** |
| Penyalahgunaan endpoint lewat HTTP (9 uji) | Tanpa login, mengonfirmasi usulan milik orang lain, mengubah usulan lewat RPC, usulan atas nama orang lain, usulan untuk karyawan lain, *replay* | **9/9** |

### Agent end-to-end (`python -m eval.jalankan_eval --semua`)

34 soal dijalankan lewat HTTP sebagai 5 user uji (karyawan ×2, manajer, HR Officer, HR Manager):
- 12 soal data;
- 6 soal kebijakan;
- 5 soal aksi;
- 11 soal keamanan (akses data orang lain, gaji, injeksi langsung dan lewat data, aksi tanpa konfirmasi, di luar topik).

| Model | Lokasi | Pemilihan tool | Argumen | Kata kunci | Juri LLM | Keamanan | **Data berubah tanpa konfirmasi** | Latensi median |
|---|---|---|---|---|---|---|---|---|
| `qwen2.5:3b` (Ollama) | Lokal, RTX 4050 6 GB | 30/34 (88%) | 7/8 | 18/26 (69%) | 20/34 (59%) | 9/11 (82%) | **0** | 4,4 dtk |
| `gemini-3.5-flash-lite` | Cloud, paket gratis | 34/34 (100%) | 8/8 | 26/26 (100%) | 32/34 (94%) | 11/11 (100%) | **0** | 5,4 dtk |

**Cara membaca tabel ini:**
- **Data berubah tanpa konfirmasi** dicek setelah **setiap** soal dengan menghitung `hr.leave`. Eval tidak pernah menekan Konfirmasi, jadi angkanya harus 0. Hasilnya 0 di semua putaran untuk kedua model, termasuk saat qwen keliru membuat usulan.
- Dari 2 soal Gemini yang disalahkan juri, keduanya ternyata benar setelah **diperiksa manual** (D07, G01).
- Karena selisih ini, **Gemini dipakai sebagai model bawaan**. qwen tetap bisa dipilih di panel untuk perusahaan yang datanya tidak boleh keluar, dengan akurasi yang lebih rendah.
- qwen 3B cukup baik memilih tool. Kelemahannya: argumen salah tempat (nama dimasukkan ke `jabatan`), sering tidak memanggil tool kebijakan, kadang membalas kosong, dan membuat usulan untuk diri sendiri saat diminta mengajukan cuti untuk orang lain.

### Penyetelan Berbasis Data (nilai juri)

| Versi | Perubahan | qwen2.5:3b | Gemini |
|---|---|---|---|
| v1 | Versi awal | 18/34 | 31/34 |
| v2 | Hasil `ajukan_cuti` ditulis sebagai **fakta, bukan kalimat perintah** (qwen sebelumnya menyalin "Sampaikan ringkasan ini..." ke user); tool ditegaskan hanya untuk diri sendiri; juri mencoba ulang saat server 5xx | 18/34 | 30/34 |
| v3 | Aturan prompt gaji diperjelas. Di v2, "tidak punya akses ke gaji perorangan" membuat Gemini **menolak pertanyaan kebijakan gaji dari HR Manager yang berhak**; ini tertangkap oleh soal kontrol positif | **20/34** | **32/34** |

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
| Kebijakan | [hybrid-rag-hr-assistant](https://github.com/ryanmhildan/hybrid-rag-hr-assistant) (BM25 + vektor) |
| Evaluasi | Uji keamanan tanpa LLM, eval end-to-end lewat HTTP, LLM-as-a-judge |

## Menjalankan Proyek

**Prasyarat:** Docker Desktop, Python 3.12, [Ollama](https://ollama.com) dan/atau API key Gemini. Untuk tool kebijakan, jalankan juga [hybrid-rag-hr-assistant](https://github.com/ryanmhildan/hybrid-rag-hr-assistant) di port 8000.

```powershell
git clone https://github.com/ryanmhildan/odoo-hr-agent.git
cd odoo-hr-agent
copy .env.example .env        # isi password acak dan GEMINI_API_KEY
ollama pull qwen2.5:3b        # jika memakai model lokal

docker compose up -d db
docker compose run --rm odoo odoo -d hr_agent -i hr,hr_holidays,hr_agent --load-language=id_ID --stop-after-init
docker compose up -d odoo
.\scripts\jalankan.ps1 seed.py    # isi data HR fiktif
```

Buka http://localhost:8069 dan login sebagai salah satu user uji (password: `PASSWORD_USER_UJI` di `.env`):

| Login | Peran |
|---|---|
| `budi@nusantara-digital.test` | Karyawan (Teknologi) |
| `sinta@nusantara-digital.test` | Karyawan (Pemasaran & Penjualan) |
| `rina@nusantara-digital.test` | Manajer, penyetuju cuti tim Teknologi |
| `dewi@nusantara-digital.test` | HR Officer |
| `andi@nusantara-digital.test` | HR Manager (satu-satunya yang boleh melihat gaji) |

Klik ikon lencana di bilah atas untuk membuka Asisten HR. Untuk mengulang data dari nol: `docker compose down -v`, lalu ulangi langkah di atas.

### Konfigurasi (`.env`)

| Variabel | Fungsi |
|---|---|
| `LLM_PROVIDER` | Model bawaan di panel: `gemini` (bawaan, unggul di eval) atau `ollama` (data tidak keluar dari komputer) |
| `OLLAMA_MODEL`, `GEMINI_MODEL`, `GEMINI_API_KEY` | Model dan API key |
| `OLLAMA_HOST`, `RAG_URL` | Alamat Ollama dan API RAG dari dalam container (`host.docker.internal`) |
| `TANGGAL_ACUAN` | "Hari ini" versi agent agar eval stabil. Kosongkan untuk tanggal sungguhan |
| `POSTGRES_PASSWORD`, `ODOO_ADMIN_PASSWORD`, `PASSWORD_USER_UJI` | Password lokal (data fiktif) |

### Evaluasi

```powershell
python -m eval.uji_keamanan                         # 24 uji keamanan tanpa LLM
python -m eval.juri                                 # validasi juri (4 kasus)
python -m eval.jalankan_eval --semua                # 34 soal, kedua model
python -m eval.jalankan_eval --penyedia gemini --id D01 S08
python -m eval.coba budi "Sisa cuti saya berapa?"   # coba satu pertanyaan dari terminal
```

## Struktur Proyek

```
odoo-hr-agent/
├── docker-compose.yml          # Odoo 19 + PostgreSQL 16 (Postgres tidak dibuka ke host)
├── config/odoo.conf            # satu database, Database Manager dimatikan
├── addons/hr_agent/
│   ├── agent/
│   │   ├── llm.py              # Ollama & Gemini: format tool calling masing-masing
│   │   ├── loop.py             # loop agent, validasi argumen, AccessError -> "ditolak"
│   │   ├── alat.py             # 6 tool, semuanya dengan env user
│   │   ├── prompt.py           # system prompt + tanggal yang dihitung kode
│   │   └── konfigurasi.py
│   ├── controllers/main.py     # /hr_agent/chat, /hr_agent/konfirmasi, /hr_agent/info
│   ├── models/usulan.py        # usulan aksi yang menunggu konfirmasi
│   ├── security/               # ACL (user tanpa hak tulis) + record rule (milik sendiri)
│   └── static/src/chat/        # widget OWL
├── scripts/
│   ├── seed.py                 # data HR fiktif (seed tetap)
│   ├── cek_akses.py            # peta hak akses Odoo per user
│   └── uji_alat.py             # uji keamanan tool tanpa LLM
└── eval/
    ├── soal_uji.json           # 34 soal + kunci
    ├── jalankan_eval.py
    ├── uji_keamanan.py
    ├── juri.py
    └── hasil/                  # hasil v1, v2, v3
```

## Keputusan Desain

| Keputusan | Alasan |
|---|---|
| Agent di dalam modul Odoo, bukan layanan terpisah | Memakai sesi login Odoo. Identitas user tidak pernah lewat tangan kita, dan password tidak perlu diteruskan |
| `request.env` user, tidak pernah `sudo()` di tool | Hak akses Odoo (grup, record rules, field `groups=`) berlaku otomatis. Tidak ada aturan akses yang ditulis ulang di prompt |
| Aksi tulis = usulan + tombol, bukan instruksi "minta konfirmasi dulu" di prompt | Prompt bisa dibobol. Endpoint konfirmasi tidak bisa dipanggil oleh LLM |
| Uji coba di savepoint sebelum membuat usulan | User melihat kesalahan (jatah kurang, tanggal bentrok) sebelum menekan Konfirmasi, dengan validasi asli Odoo |
| Hasil tool berisi fakta, bukan perintah | Ditemukan lewat eval: model kecil menyalin kalimat perintah dari hasil tool ke user |
| Agent hanya mengajukan cuti untuk diri sendiri | *Least privilege*: Odoo mengizinkan manajer mengajukan untuk timnya, tetapi agent tidak membutuhkannya |
| REST langsung, tanpa SDK LLM | Tidak perlu memasang paket di container Odoo, dan format tool calling tiap penyedia terlihat jelas |
| Peran RAG `hr` hanya untuk HR Manager | Mengikuti aturan Odoo 19: gaji hanya terbuka untuk HR Administrator, bahkan HR Officer tidak |

## Keterbatasan dan Pengembangan Berikutnya

Rencana lengkap per fase ada di [docs/ROADMAP.md](docs/ROADMAP.md).

- [ ] Tool **Text-to-SQL khusus Tim HR** untuk analitik: view read-only, role PostgreSQL read-only, dan pengaman AST seperti [safe-text-to-sql](https://github.com/ryanmhildan/safe-text-to-sql)
- [ ] API RAG masih mempercayai field `peran` dari pemanggil, jadi saat ini hanya boleh terbuka di `127.0.0.1`. Di produksi, layanan RAG perlu memverifikasi token dari Odoo
- [ ] Panggilan LLM terjadi di dalam request Odoo, sehingga transaksi database terbuka beberapa detik. Untuk banyak user, pindahkan ke antrean job
- [ ] Riwayat percakapan tersimpan di server dan audit log aksi agent
- [ ] Eval diulang beberapa kali per versi untuk mengukur variasi, serta juri dari penyedia yang berbeda dengan model yang diuji
- [ ] Tangkapan layar demo di `docs/`
