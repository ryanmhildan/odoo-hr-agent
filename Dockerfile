# Image Odoo 19 + pustaka Python yang dibutuhkan modul hr_agent.
FROM odoo:19.0

USER root
# sqlglot: mengurai SQL buatan AI menjadi AST untuk diperiksa (pengaman Text-to-SQL lapis 1).
RUN pip3 install --no-cache-dir --break-system-packages "sqlglot==30.35.0"
USER odoo
