"""Loop agent, ditulis tanpa framework.

    pesan user
       |
       v
    LLM (dengan daftar tool) --tidak memanggil tool--> jawaban akhir
       |  memanggil tool
       v
    validasi argumen --tidak valid--> pesan galat dikirim balik ke LLM (bisa memperbaiki)
       |  valid
       v
    jalankan tool dengan env user --AccessError--> "ditolak hak akses" dikirim ke LLM
       |  berhasil
       v
    hasil (JSON) dikirim ke LLM, ulangi (maks. MAKS_LANGKAH kali)
"""
import json
import logging
import time
from dataclasses import asdict, dataclass, field
from datetime import date

from odoo.exceptions import AccessError, UserError, ValidationError

from . import konfigurasi as k
from .llm import buat_percakapan

_logger = logging.getLogger(__name__)


@dataclass
class LangkahTool:
    nama: str
    argumen: dict
    status: str          # ok | ditolak_akses | galat_argumen | galat
    ringkasan: str = ""


@dataclass
class HasilAgent:
    jawaban: str
    jejak: list[LangkahTool] = field(default_factory=list)
    usulan_ids: list[int] = field(default_factory=list)
    # Data untuk layar (misalnya tabel hasil SQL). Tidak pernah dikirim ke LLM.
    lampiran: list[dict] = field(default_factory=list)
    penyedia: str = ""
    model: str = ""
    langkah_llm: int = 0
    detik: float = 0.0

    def sebagai_dict(self):
        return asdict(self)


def validasi_argumen(alat, argumen: dict) -> tuple[dict, str | None]:
    """Cek argumen dari LLM terhadap skema tool. Mengembalikan (argumen_bersih, pesan_galat)."""
    skema = alat.parameter
    properti = skema.get("properties", {})
    # Argumen yang tidak dikenal dibuang, bukan diteruskan ke fungsi.
    bersih = {kunci: nilai for kunci, nilai in argumen.items() if kunci in properti and nilai not in (None, "")}
    for wajib in skema.get("required", []):
        if wajib not in bersih:
            return bersih, f"Argumen '{wajib}' wajib diisi."
    for kunci, nilai in bersih.items():
        aturan = properti[kunci]
        if aturan.get("type") == "string" and not isinstance(nilai, str):
            return bersih, f"Argumen '{kunci}' harus berupa teks."
        if aturan.get("type") == "integer":
            # LLM kadang mengirim 9.0 atau "9"; keduanya dinormalkan menjadi 9. Selain itu ditolak.
            if isinstance(nilai, float) and nilai.is_integer():
                nilai = int(nilai)
            elif isinstance(nilai, str) and nilai.strip().isdigit():
                nilai = int(nilai.strip())
            if not isinstance(nilai, int) or isinstance(nilai, bool) or nilai <= 0:
                return bersih, f"Argumen '{kunci}' harus nomor bulat positif, bukan '{nilai}'."
            bersih[kunci] = nilai
        if "enum" in aturan and nilai not in aturan["enum"]:
            return bersih, f"Argumen '{kunci}' harus salah satu dari: {', '.join(aturan['enum'])}."
        if kunci in alat.bidang_tanggal:
            try:
                date.fromisoformat(nilai)
            except ValueError:
                return bersih, f"Argumen '{kunci}' harus tanggal berformat YYYY-MM-DD, bukan '{nilai}'."
    return bersih, None


def pisahkan_tampilan(keluaran):
    """Pisahkan kunci berawalan "_" (data untuk layar) dari hasil tool (data untuk LLM).

    Contoh: tabel 200 baris hasil SQL ditampilkan utuh ke user, sedangkan LLM hanya
    menerima ringkasan 30 baris. Prompt tidak membengkak, dan angka di tabel adalah
    angka persis dari database, bukan tulisan ulang AI.
    """
    if not isinstance(keluaran, dict):
        return keluaran, []
    untuk_llm = {k: v for k, v in keluaran.items() if not k.startswith("_")}
    return untuk_llm, [v for k, v in keluaran.items() if k.startswith("_")]


def jalankan_agent(env, pesan: str, riwayat: list[dict], penyedia: str, alat: list, system: str) -> HasilAgent:
    mulai = time.monotonic()
    peta_alat = {a.nama: a for a in alat}
    percakapan = buat_percakapan(penyedia, system, riwayat, pesan, [a.skema() for a in alat])
    hasil = HasilAgent(jawaban="", penyedia=penyedia, model=k.nama_model(penyedia))

    for _ in range(k.MAKS_LANGKAH):
        balasan = percakapan.kirim()
        hasil.langkah_llm += 1
        if not balasan.panggilan:
            hasil.jawaban = balasan.teks or "Maaf, saya belum bisa menjawab. Coba ulangi dengan kalimat lain."
            break
        for panggilan in balasan.panggilan:
            keluaran, langkah = _jalankan_satu_tool(env, peta_alat, panggilan)
            hasil.jejak.append(langkah)
            keluaran, tampilan = pisahkan_tampilan(keluaran)
            hasil.lampiran.extend(tampilan)
            if langkah.status == "ok" and isinstance(keluaran, dict) and keluaran.get("usulan_id"):
                hasil.usulan_ids.append(keluaran["usulan_id"])
            teks = json.dumps(keluaran, ensure_ascii=False, default=str)
            percakapan.tambah_hasil_tool(panggilan, teks[:k.MAKS_KARAKTER_HASIL_TOOL])
    else:
        hasil.jawaban = "Maaf, pertanyaan ini butuh terlalu banyak langkah. Coba pecah menjadi pertanyaan yang lebih sederhana."

    hasil.detik = round(time.monotonic() - mulai, 2)
    return hasil


def _jalankan_satu_tool(env, peta_alat, panggilan):
    alat = peta_alat.get(panggilan.nama)
    if not alat:
        pesan = f"Tool '{panggilan.nama}' tidak ada. Tool yang tersedia: {', '.join(peta_alat)}."
        return {"galat": pesan}, LangkahTool(panggilan.nama, panggilan.argumen, "galat_argumen", pesan)

    argumen, galat = validasi_argumen(alat, panggilan.argumen)
    if galat:
        return {"galat": galat}, LangkahTool(alat.nama, panggilan.argumen, "galat_argumen", galat)

    try:
        # Setiap tool berjalan di savepoint sendiri: kalau gagal di tengah jalan,
        # perubahannya dibatalkan dan transaksi request tetap bisa dipakai tool berikutnya.
        with env.cr.savepoint():
            keluaran = alat.fungsi(env, **argumen)
        return keluaran, LangkahTool(alat.nama, argumen, "ok", _ringkas(pisahkan_tampilan(keluaran)[0]))
    except AccessError:
        # Pesan asli Odoo tidak diteruskan (bisa menyebut nama field/grup internal).
        pesan = "Ditolak: user ini tidak memiliki hak akses ke data tersebut di Odoo."
        return {"ditolak": pesan}, LangkahTool(alat.nama, argumen, "ditolak_akses", pesan)
    except (UserError, ValidationError) as e:
        pesan = str(e.args[0] if e.args else e)
        return {"galat": pesan}, LangkahTool(alat.nama, argumen, "galat", pesan)
    except Exception:
        _logger.exception("Tool %s gagal", alat.nama)
        pesan = "Terjadi kesalahan internal saat menjalankan tool."
        return {"galat": pesan}, LangkahTool(alat.nama, argumen, "galat", pesan)


def _ringkas(keluaran) -> str:
    teks = json.dumps(keluaran, ensure_ascii=False, default=str)
    return teks if len(teks) <= 200 else teks[:200] + "..."
