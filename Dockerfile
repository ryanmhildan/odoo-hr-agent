# Image Odoo 19 + pustaka Python yang dibutuhkan modul hr_agent.
FROM odoo:19.0

USER root
# sqlglot  : mengurai SQL buatan AI menjadi AST untuk diperiksa (pengaman Text-to-SQL lapis 1).
# fastembed: embedding teks lokal (ONNX, CPU) untuk pencarian kebijakan HR (RAG).
# typing_extensions versi baru dipasang berdampingan (--ignore-installed) karena versi bawaan
# Debian tidak bisa dicopot oleh pip.
RUN pip3 install --no-cache-dir --break-system-packages --ignore-installed "typing_extensions>=4.12" \
    && pip3 install --no-cache-dir --break-system-packages "sqlglot==30.35.0" "fastembed==0.9.1"

# Model embedding diunduh saat build, bukan saat dipakai: container tetap jalan tanpa internet
# dan pertanyaan pertama tidak menunggu unduhan ~220 MB. Model sama dengan proyek RAG pertama.
ENV FASTEMBED_CACHE_PATH=/opt/fastembed
RUN python3 -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', cache_dir='/opt/fastembed')" \
    && chown -R odoo /opt/fastembed
USER odoo
