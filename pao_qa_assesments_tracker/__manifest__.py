{
    'name': 'QA Assessments',
    'version': '17.0.1.0.0',
    'author': 'Manuel Uzueta Gil',
    'summary': 'QA assessment scheduling and history',
    'category': 'Services',
    'license': 'LGPL-3',
    'depends': ['base', 'contacts', 'mail', 'purchase', 'auditordaysoff'],
    'external_dependencies': {
        'python': ['openpyxl'],
    },
    'data': [
        'security/qa_security.xml',
        'security/ir.model.access.csv',
        'views/qa_assessment_views.xml',
        'views/qa_assessment_catalog_views.xml',
        'views/res_partner_views.xml',
        'views/purchase_order_views.xml',
        'wizard/import_wizard_views.xml',
        'views/menus.xml',
        'data/cron.xml',
        'data/qa_assessment_catalog_data.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'pao_qa_assesments_tracker/static/src/css/qa_import_wizard.css',
        ],
    },
    'application': True,
    'installable': True,
}
