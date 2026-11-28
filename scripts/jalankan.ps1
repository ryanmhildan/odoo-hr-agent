# Menjalankan skrip Python di folder scripts/ di dalam container Odoo lewat `odoo shell`.
# Pemakaian (dari folder proyek):  .\scripts\jalankan.ps1 seed.py
param([Parameter(Mandatory)][string]$Skrip)
$perintah = "odoo shell -d hr_agent --db_host=`$HOST --db_user=`$USER --db_password=`$PASSWORD --no-http --log-level=warn < /mnt/scripts/$Skrip"
docker compose exec -T odoo sh -c $perintah
