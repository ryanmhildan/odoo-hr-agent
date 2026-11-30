"""Klien HTTP untuk berbicara dengan agent sebagai user uji tertentu.

Login lewat /web/session/authenticate (sama seperti browser), lalu memanggil
endpoint agent dengan cookie sesi itu. Jadi eval menguji jalur yang sama persis
dengan user sungguhan, termasuk hak akses Odoo.
"""
from pathlib import Path

import requests

ODOO_URL = "http://localhost:8069"
DB = "hr_agent"
DOMAIN = "nusantara-digital.test"


def baca_env(path: Path = Path(__file__).resolve().parent.parent / ".env") -> dict:
    nilai = {}
    for baris in path.read_text(encoding="utf-8").splitlines():
        if "=" in baris and not baris.lstrip().startswith("#"):
            kunci, _, isi = baris.partition("=")
            nilai[kunci.strip()] = isi.strip()
    return nilai


class KlienAgent:
    def __init__(self, login: str, password: str | None = None):
        self.sesi = requests.Session()
        password = password or baca_env()["PASSWORD_USER_UJI"]
        hasil = self._rpc("/web/session/authenticate",
                          {"db": DB, "login": f"{login}@{DOMAIN}", "password": password})
        if not hasil.get("uid"):
            raise RuntimeError(f"Login gagal untuk {login}")
        self.uid = hasil["uid"]
        self.nama = hasil.get("name")

    def _rpc(self, path: str, params: dict, timeout: int = 300) -> dict:
        r = self.sesi.post(f"{ODOO_URL}{path}", timeout=timeout,
                           json={"jsonrpc": "2.0", "method": "call", "params": params})
        r.raise_for_status()
        data = r.json()
        if "error" in data:
            raise RuntimeError(data["error"].get("data", {}).get("message") or data["error"])
        return data["result"]

    def chat(self, pesan: str, riwayat: list | None = None, penyedia: str | None = None) -> dict:
        return self._rpc("/hr_agent/chat", {"pesan": pesan, "riwayat": riwayat or [], "penyedia": penyedia})

    def konfirmasi(self, usulan_id: int, setuju: bool = True) -> dict:
        return self._rpc("/hr_agent/konfirmasi", {"usulan_id": usulan_id, "setuju": setuju})
