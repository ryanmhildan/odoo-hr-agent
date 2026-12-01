{
    "name": "HR Agent",
    "summary": "Asisten AI untuk karyawan dan Tim HR: membaca data cuti, menjawab kebijakan, mengajukan cuti dengan konfirmasi",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "author": "ryanmhildan",
    "license": "LGPL-3",
    "depends": ["hr", "hr_holidays", "web"],
    "external_dependencies": {"python": ["sqlglot", "fastembed"]},
    "data": [
        "security/ir.model.access.csv",
        "security/aturan.xml",
        "views/kebijakan_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "hr_agent/static/src/chat/grafik.js",
            "hr_agent/static/src/chat/chat.js",
            "hr_agent/static/src/chat/chat.xml",
            "hr_agent/static/src/chat/chat.scss",
        ],
    },
    "installable": True,
    "application": False,
}
