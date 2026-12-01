"""Dokumen kebijakan HR sebagai record Odoo (RAG di dalam Odoo).

Sebelumnya kebijakan dijawab oleh layanan RAG terpisah yang MEMPERCAYAI field `peran`
dari pemanggil. Sekarang dokumen adalah record Odoo, sehingga hak aksesnya diatur record
rule seperti data lain:
  - dokumen berlabel "semua" -> semua karyawan
  - dokumen berlabel "hr"    -> hanya HR Manager (sama dengan aturan gaji di Odoo 19)

Vektor embedding disimpan di kolom `embedding vector(384)` (ekstensi pgvector). Kolom itu
tidak didaftarkan sebagai field Odoo, karena Odoo tidak punya tipe field vektor; kolomnya
dibuat di init() dan diisi lewat SQL saat dokumen diindeks.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..agent.rag.embedding import DIMENSI, embed, sebagai_literal
from ..agent.rag.potong import potong_per_bagian

FIELD_PEMICU_INDEKS = {"name", "nomor", "isi"}


class HrKebijakanDokumen(models.Model):
    _name = "hr.kebijakan.dokumen"
    _description = "Dokumen Kebijakan HR"
    _order = "nomor, id"

    name = fields.Char("Judul", required=True)
    nomor = fields.Char("Nomor Dokumen", help="Misalnya PER-HR-001")
    akses = fields.Selection([("semua", "Semua karyawan"), ("hr", "Rahasia: hanya HR Manager")],
                             required=True, default="semua")
    isi = fields.Text("Isi (Markdown)", required=True,
                      help="Setiap pasal diawali judul '## ...'. Satu pasal menjadi satu potongan pencarian.")
    potongan_ids = fields.One2many("hr.kebijakan.potongan", "dokumen_id", string="Potongan")
    jumlah_potongan = fields.Integer(compute="_compute_jumlah_potongan")
    active = fields.Boolean(default=True)

    @api.depends("potongan_ids")
    def _compute_jumlah_potongan(self):
        for dok in self:
            dok.jumlah_potongan = len(dok.potongan_ids)

    @api.model_create_multi
    def create(self, vals_list):
        dokumen = super().create(vals_list)
        dokumen._indeks()
        return dokumen

    def write(self, vals):
        hasil = super().write(vals)
        if FIELD_PEMICU_INDEKS & set(vals):
            self._indeks()
        return hasil

    def action_indeks_ulang(self):
        self._indeks()

    def _indeks(self):
        """Potong per pasal, ubah ke vektor, simpan. Potongan lama dihapus dulu (unggah ulang = perbarui).

        Potongan ditulis dengan sudo(): user tidak pernah punya hak tulis langsung ke potongan,
        yang boleh mengubah hanyalah siklus hidup dokumen (yang hak tulisnya khusus HR Manager).
        """
        Potongan = self.env["hr.kebijakan.potongan"].sudo()
        for dok in self:
            Potongan.search([("dokumen_id", "=", dok.id)]).unlink()
            bagian = potong_per_bagian(dok.isi or "")
            if not bagian:
                raise UserError(_("Dokumen kosong, tidak ada yang bisa diindeks."))
            # Judul dokumen ikut di-embed agar potongan tetap punya konteks (sama dengan proyek 1).
            teks = [f"{dok.name} - {isi}" for _, isi in bagian]
            for urutan, ((judul_bagian, _), isi, vektor) in enumerate(zip(bagian, teks, embed(teks))):
                potongan = Potongan.create({"dokumen_id": dok.id, "urutan": urutan,
                                            "bagian": judul_bagian, "teks": isi})
                self.env.cr.execute("UPDATE hr_kebijakan_potongan SET embedding = %s::vector WHERE id = %s",
                                    (sebagai_literal(vektor), potongan.id))


class HrKebijakanPotongan(models.Model):
    _name = "hr.kebijakan.potongan"
    _description = "Potongan Dokumen Kebijakan HR"
    _order = "dokumen_id, urutan"

    dokumen_id = fields.Many2one("hr.kebijakan.dokumen", required=True, ondelete="cascade", index=True)
    urutan = fields.Integer()
    bagian = fields.Char("Bagian")
    teks = fields.Text()
    # Disimpan di potongan agar record rule bisa menyaring langsung di tabel ini.
    akses = fields.Selection(related="dokumen_id.akses", store=True, index=True)
    dokumen_aktif = fields.Boolean(related="dokumen_id.active", store=True)

    def init(self):
        self.env.cr.execute("CREATE EXTENSION IF NOT EXISTS vector")
        self.env.cr.execute(f"ALTER TABLE hr_kebijakan_potongan ADD COLUMN IF NOT EXISTS embedding vector({DIMENSI})")
