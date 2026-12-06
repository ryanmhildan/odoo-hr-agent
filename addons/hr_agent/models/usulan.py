"""Usulan aksi dari agent yang menunggu konfirmasi user.

Tool yang mengubah data (misalnya ajukan_cuti) tidak pernah langsung mengubah
data. Tool itu hanya membuat record usulan ini. Data baru berubah saat user
menekan tombol Konfirmasi di layar, yang memanggil `jalankan()` lewat endpoint
/hr_agent/konfirmasi. LLM tidak punya tool untuk memanggil endpoint itu, jadi
konfirmasi ditegakkan oleh kode, bukan oleh prompt.
"""
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

MASA_BERLAKU_MENIT = 15


class HrAgentUsulan(models.Model):
    _name = "hr.agent.usulan"
    _description = "Usulan Aksi HR Agent"
    _order = "id desc"

    user_id = fields.Many2one("res.users", required=True, readonly=True, default=lambda self: self.env.user,
                              ondelete="cascade", index=True)
    jenis = fields.Selection([
        ("ajukan_cuti", "Ajukan Cuti"),
        ("batalkan_cuti", "Batalkan Cuti"),
    ], required=True, readonly=True)
    data = fields.Json(required=True, readonly=True)
    ringkasan = fields.Char(required=True, readonly=True)
    state = fields.Selection([
        ("menunggu", "Menunggu Konfirmasi"),
        ("dijalankan", "Dijalankan"),
        ("dibatalkan", "Dibatalkan"),
        ("gagal", "Gagal"),
    ], default="menunggu", required=True)
    kedaluwarsa = fields.Datetime(required=True, readonly=True,
                                  default=lambda self: fields.Datetime.now() + timedelta(minutes=MASA_BERLAKU_MENIT))
    hasil = fields.Char(readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # Usulan selalu milik user yang sedang login, tidak bisa dibuat atas nama orang lain.
            vals["user_id"] = self.env.uid
        return super().create(vals_list)

    def _cek_bisa_diputuskan(self):
        self.ensure_one()
        if self.user_id != self.env.user:
            raise UserError(_("Usulan ini bukan milik Anda."))
        if self.state != "menunggu":
            raise UserError(_("Usulan ini sudah diputuskan sebelumnya."))
        if self.kedaluwarsa < fields.Datetime.now():
            raise UserError(_("Usulan sudah kedaluwarsa. Silakan minta ulang ke asisten."))

    def jalankan(self):
        """Dipanggil HANYA dari endpoint konfirmasi (klik user). Berjalan dengan env user, bukan sudo."""
        self._cek_bisa_diputuskan()
        if self.jenis == "ajukan_cuti":
            d = self.data
            # Agent hanya mengajukan cuti untuk diri sendiri (least privilege), walaupun
            # Odoo mengizinkan manajer/HR mengajukan atas nama orang lain.
            karyawan = self.env.user.employee_id
            if not karyawan or karyawan.id != d["employee_id"]:
                raise UserError(_("Usulan cuti hanya bisa dijalankan untuk diri sendiri."))
            cuti = self.env["hr.leave"].create({
                "employee_id": karyawan.id,
                "holiday_status_id": d["holiday_status_id"],
                "request_date_from": d["tanggal_mulai"],
                "request_date_to": d["tanggal_selesai"],
                # `name` (bukan private_name): field private_name hanya boleh ditulis penanggung jawab cuti.
                "name": d.get("alasan") or False,
            })
            self._ubah_status("dijalankan", f"hr.leave,{cuti.id}")
            status = {"confirm": "menunggu persetujuan", "validate1": "menunggu persetujuan kedua",
                      "validate": "disetujui"}.get(cuti.state, cuti.state)
            return {"cuti_id": cuti.id, "status": status,
                    "jumlah_hari": cuti.number_of_days}
        if self.jenis == "batalkan_cuti":
            d = self.data
            karyawan = self.env.user.employee_id
            if not karyawan or karyawan.id != d["employee_id"]:
                raise UserError(_("Pembatalan cuti hanya bisa dijalankan untuk diri sendiri."))
            # search() memakai env user (tanpa sudo): record rule Odoo tetap berlaku.
            cuti = self.env["hr.leave"].search([
                ("id", "=", d["cuti_id"]),
                ("employee_id", "=", karyawan.id),
            ])
            if not cuti:
                raise UserError(_("Pengajuan cuti tidak ditemukan atau sudah dibatalkan."))
            if cuti.state != "confirm":
                raise UserError(_("Hanya pengajuan cuti yang masih menunggu persetujuan yang dapat dibatalkan."))
            info = {
                "cuti_id": cuti.id,
                "jenis_cuti": cuti.holiday_status_id.name,
                "tanggal_mulai": str(cuti.request_date_from),
                "tanggal_selesai": str(cuti.request_date_to),
                "jumlah_hari": cuti.number_of_days,
            }
            cuti.unlink()
            self._ubah_status("dijalankan", f"hr.leave,{info['cuti_id']}")
            return info
        raise UserError(_("Jenis usulan tidak dikenal."))

    def batalkan(self):
        self._cek_bisa_diputuskan()
        self._ubah_status("dibatalkan")

    def _ubah_status(self, state, hasil=False):
        # User tidak punya hak tulis ke model ini (lihat ir.model.access.csv), jadi usulan
        # tidak bisa diubah atau "dihidupkan lagi" lewat RPC langsung. Status hanya diubah
        # di sini, setelah semua pemeriksaan di atas lolos.
        self.sudo().write({"state": state, "hasil": hasil})
