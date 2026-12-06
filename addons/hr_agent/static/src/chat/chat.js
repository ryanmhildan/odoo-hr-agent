// Widget chat HR Agent di bilah atas (systray) Odoo.
//
// Widget ini hanya tampilan. Semua keputusan keamanan ada di server:
// - identitas user diambil dari sesi Odoo oleh endpoint (auth='user');
// - tombol Konfirmasi/Batal memanggil /hr_agent/konfirmasi, satu-satunya jalan
//   untuk menjalankan usulan. LLM tidak punya akses ke tombol ini.
import { Component, markup, useEffect, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";
import { escape } from "@web/core/utils/strings";
import { buatGrafik } from "@hr_agent/chat/grafik";

const NAMA_TOOL = {
    profil_saya: "Profil saya",
    sisa_cuti: "Saldo cuti",
    daftar_cuti: "Daftar cuti",
    cari_karyawan: "Direktori karyawan",
    cari_kebijakan: "Cari kebijakan HR",
    ajukan_cuti: "Siapkan pengajuan cuti",
    batalkan_cuti: "Siapkan pembatalan cuti",
};

const CONTOH_PERTANYAAN = [
    "Sisa cuti tahunan saya berapa?",
    "Siapa saja yang cuti minggu ini?",
    "Cuti menikah dapat berapa hari?",
    "Siapa kepala departemen Keuangan?",
];

const MAKS_RIWAYAT = 10;
const FORMAT_ANGKA = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 });

// Markdown sederhana (tebal, miring, daftar) dari jawaban LLM.
// Teks DI-ESCAPE DULU, baru diberi tag. Jawaban LLM bisa memuat potongan data dari
// Odoo, dan data itu bisa berisi HTML jahat; tanpa escape, itu menjadi celah XSS.
function formatTeks(teks) {
    const inline = (s) =>
        s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>");
    let html = "";
    let daftar = null; // "ul" | "ol" | null
    for (const baris of escape(teks || "").split("\n")) {
        const butir = baris.match(/^\s*[-*•]\s+(.*)$/);
        const nomor = baris.match(/^\s*\d+[.)]\s+(.*)$/);
        const tipe = butir ? "ul" : nomor ? "ol" : null;
        if (daftar && tipe !== daftar) {
            html += `</${daftar}>`;
            daftar = null;
        }
        if (tipe) {
            if (!daftar) {
                html += `<${tipe}>`;
                daftar = tipe;
            }
            html += `<li>${inline((butir || nomor)[1])}</li>`;
        } else if (baris.trim()) {
            html += `<p>${inline(baris)}</p>`;
        }
    }
    if (daftar) {
        html += `</${daftar}>`;
    }
    return markup(html);
}

export class HrAgentChat extends Component {
    static template = "hr_agent.Chat";
    static props = {};

    setup() {
        this.namaUser = user.name;
        this.contoh = CONTOH_PERTANYAAN;
        this.namaTool = NAMA_TOOL;
        this.formatTeks = formatTeks;
        this.nomor = 0;
        this.state = useState({
            terbuka: false,
            pesan: [],
            input: "",
            memuat: false,
            penyedia: "",
            daftarPenyedia: [],
        });
        this.daftarRef = useRef("daftar");
        this.inputRef = useRef("input");

        // Gulir ke pesan terbaru setiap ada pesan baru.
        useEffect(
            () => {
                const el = this.daftarRef.el;
                if (el) {
                    el.scrollTop = el.scrollHeight;
                }
            },
            () => [this.state.pesan.length, this.state.memuat, this.state.terbuka]
        );
        useEffect(
            (terbuka) => {
                if (terbuka) {
                    this.inputRef.el?.focus();
                }
            },
            () => [this.state.terbuka]
        );
    }

    async buka() {
        this.state.terbuka = !this.state.terbuka;
        if (this.state.terbuka && !this.state.daftarPenyedia.length) {
            const info = await rpc("/hr_agent/info");
            this.state.daftarPenyedia = info.daftar;
            this.state.penyedia = info.bawaan;
        }
    }

    tutup() {
        this.state.terbuka = false;
    }

    bersihkan() {
        this.state.pesan = [];
        this.inputRef.el?.focus();
    }

    tambahPesan(data) {
        this.state.pesan.push({ id: ++this.nomor, ...data });
    }

    async kirim(teksLangsung) {
        const teks = (teksLangsung ?? this.state.input).trim();
        if (!teks || this.state.memuat) {
            return;
        }
        // Riwayat hanya berisi teks percakapan (tanpa jejak tool), maksimal 10 pesan terakhir.
        const riwayat = this.state.pesan
            .filter((p) => !p.galat)
            .slice(-MAKS_RIWAYAT)
            .map((p) => ({ peran: p.peran, teks: p.teks }));
        this.tambahPesan({ peran: "user", teks });
        this.state.input = "";
        // Dikosongkan langsung juga: jika teks ditempel lalu Enter ditekan sebelum OWL sempat
        // menggambar ulang, t-model tidak melihat perubahan dan teks lama tetap tertinggal.
        if (this.inputRef.el) {
            this.inputRef.el.value = "";
        }
        this.state.memuat = true;
        try {
            const hasil = await rpc("/hr_agent/chat", {
                pesan: teks,
                riwayat,
                penyedia: this.state.penyedia,
            });
            if (hasil.galat) {
                this.tambahPesan({ peran: "asisten", teks: hasil.galat, galat: true });
            } else {
                this.tambahPesan({
                    peran: "asisten",
                    teks: hasil.jawaban,
                    jejak: hasil.jejak,
                    usulan: hasil.usulan.map((u) => ({ ...u, status: "menunggu", pesan: "" })),
                    // Jenis grafik dipilih oleh kode (bukan AI) dari bentuk data hasil query.
                    lampiran: (hasil.lampiran || []).map((l) => {
                        const grafik = l.jenis === "tabel" ? buatGrafik(l) : null;
                        return { ...l, grafik, tampilan: grafik ? "grafik" : "tabel" };
                    }),
                    info: `${hasil.model} · ${hasil.detik} dtk`,
                });
            }
        } catch {
            this.tambahPesan({
                peran: "asisten",
                teks: "Gagal menghubungi server. Coba lagi sebentar.",
                galat: true,
            });
        } finally {
            this.state.memuat = false;
            this.inputRef.el?.focus();
        }
    }

    async putuskan(usulan, setuju) {
        if (usulan.status !== "menunggu") {
            return;
        }
        usulan.status = "memproses";
        try {
            const hasil = await rpc("/hr_agent/konfirmasi", { usulan_id: usulan.id, setuju });
            usulan.status = hasil.ok ? (setuju ? "dijalankan" : "dibatalkan") : "gagal";
            usulan.pesan = hasil.pesan;
        } catch {
            usulan.status = "gagal";
            usulan.pesan = "Gagal menghubungi server.";
        }
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            this.kirim();
        }
    }

    onPanelKeydown(ev) {
        if (ev.key === "Escape") {
            this.tutup();
        }
    }

    // Sel tabel ditampilkan dengan t-esc (selalu di-escape), jadi isi data yang berbahaya tetap teks biasa.
    formatSel(nilai) {
        if (nilai === null || nilai === undefined) {
            return "-";
        }
        if (typeof nilai === "number") {
            return FORMAT_ANGKA.format(nilai);
        }
        return String(nilai);
    }

    judulKolom(nama) {
        return nama.replace(/_/g, " ");
    }

    adalahAngka(nilai) {
        return typeof nilai === "number";
    }

    async salinSql(lampiran) {
        try {
            await navigator.clipboard.writeText(lampiran.sql);
            lampiran.tersalin = true;
            setTimeout(() => (lampiran.tersalin = false), 2000);
        } catch {
            lampiran.tersalin = false;
        }
    }

    ikonStatus(status) {
        return {
            ok: "fa-check text-success",
            ditolak_akses: "fa-lock text-danger",
            galat_argumen: "fa-exclamation-triangle text-warning",
            galat: "fa-exclamation-triangle text-warning",
        }[status];
    }
}

registry.category("systray").add("hr_agent.Chat", { Component: HrAgentChat }, { sequence: 30 });
