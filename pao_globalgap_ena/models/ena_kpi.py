# -*- coding: utf-8 -*-
from datetime import date

from odoo import api, fields, models


class EnaKpi(models.Model):
    """Meta anual de auditorías no anunciadas (una por año)."""
    _name = 'ena.kpi'
    _description = 'Meta anual de auditorías no anunciadas'
    _order = 'anio desc'

    anio = fields.Integer(
        string='Año',
        required=True,
        default=lambda self: date.today().year,
    )
    meta = fields.Integer(
        string='Meta de auditorías',
        required=True,
        help='Número de auditorías no anunciadas a realizar en el año.',
    )

    _sql_constraints = [
        ('anio_unique', 'unique(anio)', 'Ya existe una meta registrada para ese año.'),
        ('meta_positiva', 'CHECK(meta > 0)', 'La meta debe ser mayor a 0.'),
    ]

    @api.depends('anio')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f'Meta {rec.anio}'
