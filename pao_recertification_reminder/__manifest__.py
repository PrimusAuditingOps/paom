{
    'name': 'PAO: Recertification Reminder',
    'version': '17.0.1.0.0',
    'author': 'PAO',
    'category': 'Sales',
    'website': 'https://paomx.com',
    'summary': 'Recertification reminders by WhatsApp for B and C customers',
    'description': """
        Phase 1: data model, configuration, security and views.
        One recertification record per registration number and audit cycle,
        reminder contacts with WhatsApp consent, and certification result
        and date captured on the purchase order line.
    """,
    'depends': [
        'mail',
        'website',
        'whatsapp',
        'purchase',
        'sale',
        'servicereferralagreement',
        'pao_customer_abc_classification',
    ],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'security/rules.xml',
        'data/sequence.xml',
        'data/lost_reason_data.xml',
        'data/config_data.xml',
        'data/mail_template.xml',
        'data/cron_data.xml',
        'views/pao_recert_config_views.xml',
        'views/pao_recert_contact_views.xml',
        'views/pao_recertification_views.xml',
        'views/registrynumber_views.xml',
        'views/purchase_order_views.xml',
        'views/pao_recert_lost_reason_views.xml',
        'views/consent_templates.xml',
        'views/menus.xml',
    ],
    'license': 'LGPL-3',
    'installable': True,
    'application': False,
}
