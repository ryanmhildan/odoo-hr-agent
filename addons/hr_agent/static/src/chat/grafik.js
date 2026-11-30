// Memilih dan menghitung grafik untuk hasil Text-to-SQL (SVG buatan sendiri, tanpa library).
//
// Aturan pemilihan (sama seperti proyek safe-text-to-sql), diputuskan oleh KODE, bukan AI:
//   - 1 baris x 1 kolom angka                  -> angka besar
//   - kolom label berupa waktu (bulan/tanggal)   -> grafik garis
//   - kolom label berupa kategori               -> grafik batang horizontal
//   - selain itu (tidak ada angka, terlalu banyak baris) -> hanya tabel
// Fungsi ini murni (tanpa OWL), jadi mudah diuji dan dijelaskan.

const MAKS_TITIK = 24;
const POLA_WAKTU = /bulan|tanggal|tahun|periode|minggu|month|date|year/i;
const NAMA_BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
const FORMAT_RINGKAS = new Intl.NumberFormat("id-ID", { notation: "compact", maximumFractionDigits: 1 });
const FORMAT_LENGKAP = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 });

// Ukuran kanvas SVG (viewBox); SVG menyesuaikan lebar panel secara otomatis.
// Kanvas sempit agar teks tidak ikut mengecil saat SVG diregangkan ke lebar panel (~380px).
const LEBAR = 300;
const TINGGI_BATANG = 24;
const RUANG_LABEL = 104;
const RUANG_NILAI = 40;

function adalahAngka(v) {
    return typeof v === "number" && Number.isFinite(v);
}

function labelWaktu(nilai, namaKolom) {
    // 3 (kolom "bulan") -> "Mar";  "2026-03" atau "2026-03-01" -> "Mar 26"
    if (adalahAngka(nilai) && /bulan|month/i.test(namaKolom) && nilai >= 1 && nilai <= 12) {
        return NAMA_BULAN[nilai - 1];
    }
    const cocok = typeof nilai === "string" && nilai.match(/^(\d{4})-(\d{2})/);
    if (cocok) {
        return `${NAMA_BULAN[Number(cocok[2]) - 1]} ${cocok[1].slice(2)}`;
    }
    return String(nilai);
}

function potong(teks, maks) {
    return teks.length > maks ? teks.slice(0, maks - 1) + "…" : teks;
}

export function formatRingkas(n) {
    return FORMAT_RINGKAS.format(n);
}

export function buatGrafik({ kolom, baris }) {
    if (!baris.length || !kolom.length) {
        return null;
    }
    const kolomAngka = kolom.map((_, i) => baris.every((b) => b[i] === null || adalahAngka(b[i])));

    // Satu nilai: tampilkan sebagai angka besar.
    if (baris.length === 1 && kolom.length === 1 && kolomAngka[0] && adalahAngka(baris[0][0])) {
        return { jenis: "angka", nilai: FORMAT_LENGKAP.format(baris[0][0]), judul: kolom[0].replace(/_/g, " ") };
    }
    if (baris.length < 2 || baris.length > MAKS_TITIK) {
        return null;
    }

    // Kolom label: kolom bernama waktu, atau kolom teks pertama. Kolom nilai: angka pertama selain label.
    let iLabel = kolom.findIndex((k) => POLA_WAKTU.test(k));
    if (iLabel < 0) {
        iLabel = kolomAngka.findIndex((angka) => !angka);
    }
    const iNilai = kolomAngka.findIndex((angka, i) => angka && i !== iLabel);
    if (iLabel < 0 || iNilai < 0) {
        return null;
    }
    const waktu = POLA_WAKTU.test(kolom[iLabel]);
    const titik = baris.map((b) => ({
        label: waktu ? labelWaktu(b[iLabel], kolom[iLabel]) : String(b[iLabel] ?? "-"),
        nilai: b[iNilai] ?? 0,
    }));
    const maks = Math.max(...titik.map((t) => t.nilai), 0) || 1;
    const judul = `${kolom[iNilai].replace(/_/g, " ")} per ${kolom[iLabel].replace(/_/g, " ")}`;

    if (waktu) {
        return garis(titik, maks, judul);
    }
    return batang(titik, maks, judul);
}

function batang(titik, maks, judul) {
    const lebarArea = LEBAR - RUANG_LABEL - RUANG_NILAI;
    return {
        jenis: "batang",
        judul,
        lebar: LEBAR,
        tinggi: titik.length * TINGGI_BATANG + 4,
        batang: titik.map((t, i) => ({
            y: i * TINGGI_BATANG + 2,
            label: potong(t.label, 15),
            labelLengkap: t.label,
            x: RUANG_LABEL,
            lebar: Math.max((t.nilai / maks) * lebarArea, 1),
            tinggi: TINGGI_BATANG - 6,
            teksNilai: formatRingkas(t.nilai),
            nilaiLengkap: FORMAT_LENGKAP.format(t.nilai),
            xNilai: RUANG_LABEL + Math.max((t.nilai / maks) * lebarArea, 1) + 4,
        })),
    };
}

function garis(titik, maks, judul) {
    const kiri = 34, kanan = 12, atas = 12, tinggiArea = 110, bawah = 22;
    const lebarArea = LEBAR - kiri - kanan;
    const langkah = titik.length > 1 ? lebarArea / (titik.length - 1) : 0;
    const titikXY = titik.map((t, i) => ({
        x: kiri + i * langkah,
        y: atas + tinggiArea - (t.nilai / maks) * tinggiArea,
        label: t.label,
        nilaiLengkap: FORMAT_LENGKAP.format(t.nilai),
        // Label sumbu-x hanya untuk sebagian titik agar tidak bertumpuk.
        tampilLabel: titik.length <= 8 || i % Math.ceil(titik.length / 6) === 0 || i === titik.length - 1,
    }));
    return {
        jenis: "garis",
        judul,
        lebar: LEBAR,
        tinggi: atas + tinggiArea + bawah,
        kiri,
        atas,
        bawahArea: atas + tinggiArea,
        kananArea: LEBAR - kanan,
        teksMaks: formatRingkas(maks),
        poin: titikXY.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" "),
        titik: titikXY,
        yLabelX: atas + tinggiArea + 15,
    };
}
