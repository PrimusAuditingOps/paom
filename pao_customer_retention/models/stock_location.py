# -*- coding: utf-8 -*-
from odoo import fields, models


class StockLocation(models.Model):
    _inherit = 'stock.location'

    retention_user_id = fields.Many2one(
        'res.users', string='Vendedor (programa de retención)', copy=False,
        index=True, domain=[('share', '=', False)],
        help='Las entregas de beneficios de esta persona salen de esta ubicación.')

    _sql_constraints = [
        ('retention_user_uniq', 'unique(retention_user_id, company_id)',
         'Este vendedor ya tiene una ubicación asignada en la compañía.'),
    ]
