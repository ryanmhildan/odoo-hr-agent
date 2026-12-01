#!/usr/bin/env bash
# Versi Linux/macOS dari jalankan.ps1 (juga dipakai CI): menjalankan skrip Python di folder scripts/
# di dalam container Odoo lewat `odoo shell`.
# Pemakaian (dari folder proyek):  bash scripts/jalankan.sh seed.py
set -euo pipefail
skrip="${1:?Pemakaian: bash scripts/jalankan.sh <nama-skrip.py>}"
docker compose exec -T odoo sh -c \
  "odoo shell -d hr_agent --db_host=\$HOST --db_user=\$USER --db_password=\$PASSWORD --no-http --log-level=warn < /mnt/scripts/$skrip"
