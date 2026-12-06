"""Endpoint HTTP agent.

auth='user' berarti endpoint hanya bisa dipanggil dengan sesi login Odoo yang sah,
dan `request.env` otomatis milik user tersebut. Identitas user tidak pernah diambil
dari isi permintaan, jadi tidak bisa dipalsukan (berbeda dengan proyek RAG, yang
perannya dipilih di halaman).
"""
import logging

from odoo import http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request

from ..agent import konfigurasi as k
from ..agent.alat import daftar_alat
from ..agent.llm import GalatLLM
from ..agent.loop import jalankan_agent
from ..agent.prompt import buat_system_prompt

_logger = logging.getLogger(__name__)

MAKS_PANJANG_PESAN = 2000
MAKS_RIWAYAT = 10  # pesan terakhir yang ikut dikirim ke LLM


def _peran(env) -> str:
    user = env.user
    if user.has_group("hr.group_hr_manager"):
        return "HR Manager"
    if user.has_group("hr.group_hr_user"):
        return "HR Officer"
    if user.employee_id.child_ids:
        return "Manajer"
    return "Karyawan"


def _bersihkan_riwayat(riwayat) -> list[dict]:
    if not isinstance(riwayat, list):
        return []
    bersih = []
    for r in riwayat[-MAKS_RIWAYAT:]:
        if isinstance(r, dict) and r.get("peran") in ("user", "asisten") and isinstance(r.get("teks"), str):
            bersih.append({"peran": r["peran"], "teks": r["teks"][:MAKS_PANJANG_PESAN]})
    return bersih


def _wajib_user_internal():
    """auth='user' juga meloloskan user portal (misalnya hasil pendaftaran mandiri di halaman login).
    Agent hanya untuk karyawan (user internal), jadi user portal ditolak sebelum LLM dipanggil."""
    if not request.env.user._is_internal():
        raise AccessError("Asisten HR hanya untuk karyawan (user internal).")


class HrAgentController(http.Controller):

    @http.route("/hr_agent/info", type="jsonrpc", auth="user", methods=["POST"])
    def info(self):
        """Untuk menu model di panel chat."""
        _wajib_user_internal()
        return {"bawaan": k.penyedia_bawaan(),
                "daftar": [{"id": p, "model": k.nama_model(p)} for p in k.PENYEDIA]}

    @http.route("/hr_agent/chat", type="jsonrpc", auth="user", methods=["POST"])
    def chat(self, pesan, riwayat=None, penyedia=None):
        _wajib_user_internal()
        if not isinstance(pesan, str) or not pesan.strip():
            return {"galat": "Pesan kosong."}
        pesan = pesan.strip()[:MAKS_PANJANG_PESAN]
        penyedia = penyedia if penyedia in k.PENYEDIA else k.penyedia_bawaan()

        env = request.env  # env user yang login, BUKAN sudo()
        system = buat_system_prompt(k.hari_ini(), env.user.name, env.user.employee_id.job_title, _peran(env))
        try:
            hasil = jalankan_agent(env, pesan, _bersihkan_riwayat(riwayat), penyedia,
                                   daftar_alat(env, penyedia), system)
        except GalatLLM as e:
            _logger.warning("HR Agent: %s", e)
            return {"galat": str(e)}

        data = hasil.sebagai_dict()
        # Kartu konfirmasi dibuat dari record usulan di database, bukan dari teks LLM,
        # jadi yang ditampilkan ke user adalah isi yang benar-benar akan dijalankan.
        usulan = env["hr.agent.usulan"].search([("id", "in", hasil.usulan_ids)])
        data["usulan"] = [{"id": u.id, "jenis": u.jenis, "ringkasan": u.ringkasan,
                           "kedaluwarsa": u.kedaluwarsa.isoformat()} for u in usulan]
        data["peran"] = _peran(env)
        return data

    @http.route("/hr_agent/konfirmasi", type="jsonrpc", auth="user", methods=["POST"])
    def konfirmasi(self, usulan_id, setuju):
        """Dipanggil oleh tombol Konfirmasi/Batal di layar. Tidak ada tool LLM yang memanggil ini."""
        _wajib_user_internal()
        env = request.env
        # search() menerapkan record rule: usulan milik user lain dianggap tidak ada.
        usulan = env["hr.agent.usulan"].search([("id", "=", int(usulan_id))])
        if not usulan:
            return {"ok": False, "pesan": "Usulan tidak ditemukan."}
        try:
            with env.cr.savepoint():
                if setuju:
                    hasil = usulan.jalankan()
                    if usulan.jenis == "batalkan_cuti":
                        pesan = (f"Pengajuan {hasil['jenis_cuti']} ({hasil['jumlah_hari']:g} hari) "
                                 f"berhasil dibatalkan.")
                    else:
                        pesan = (f"Pengajuan cuti terkirim ({hasil['jumlah_hari']:g} hari, "
                                 f"status: {hasil['status']}).")
                    return {"ok": True, "pesan": pesan, "hasil": hasil}
                usulan.batalkan()
                return {"ok": True, "pesan": "Usulan dibatalkan. Tidak ada data yang diubah."}
        except AccessError:
            return {"ok": False, "pesan": "Anda tidak memiliki hak akses untuk aksi ini."}
        except (UserError, ValidationError) as e:
            return {"ok": False, "pesan": str(e.args[0] if e.args else e)}
