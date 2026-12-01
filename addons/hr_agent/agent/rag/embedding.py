"""Mengubah teks menjadi vektor 384 angka yang mewakili maknanya (lokal, CPU, tanpa API).

Model yang sama dengan proyek RAG pertama, jadi angka retrieval bisa dibandingkan.
Model sudah diunduh saat image dibangun (lihat Dockerfile), jadi tidak butuh internet.
"""
import os
from functools import lru_cache

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIMENSI = 384


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding  # diimpor saat dipakai: Odoo tetap bisa start tanpa fastembed
    return TextEmbedding(MODEL, cache_dir=os.getenv("FASTEMBED_CACHE_PATH", "/opt/fastembed"))


def embed(teks: list[str]) -> list[list[float]]:
    return [v.tolist() for v in _model().embed(teks)]


def sebagai_literal(vektor: list[float]) -> str:
    """Format teks yang dipahami pgvector: '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{x:.6f}" for x in vektor) + "]"
