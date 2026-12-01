# -*- coding: utf-8 -*-
{
    'name': 'PAO Programa de retención',
    'version': '17.0.1.0.0',
    'category': 'Sales/CRM',
    'summary': 'Registro e inversión de los beneficios otorgados a cada cliente',
    'author': 'Samuel Castro',
    'license': 'LGPL-3',
    'depends': [
        'contacts',
        'sale',
        'stock',
    ],
    'data': [
        'security/pao_retention_security.xml',
        'security/ir.model.access.csv',
        'data/pao_retention_benefit_type_data.xml',
        'views/pao_retention_benefit_type_views.xml',
        'views/pao_retention_benefit_views.xml',
        'views/res_partner_views.xml',
        'views/stock_location_views.xml',
        'views/pao_retention_stock_views.xml',
        'views/pao_retention_menus.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
