# -*- coding: utf-8 -*-
from odoo import fields, models


class PaoRetentionBenefitType(models.Model):
    _name = 'pao.retention.benefit.type'
    _description = 'Tipo de beneficio de retención'
    _order = 'sequence, name'

    name = fields.Char(string='Nombre', required=True)
    sequence = fields.Integer(string='Secuencia', default=10)
    active = fields.Boolean(string='Activo', default=True)
    use_product = fields.Boolean(
        string='Usa producto',
        help='La línea pide un producto y toma su costo como precio unitario.')
    create_event = fields.Boolean(
        string='Crea cita en calendario',
        help='Al guardar el beneficio se crea una cita para el responsable en la fecha indicada.')
    quantity_help = fields.Char(string='Qué se captura en cantidad')

    _sql_constraints = [
        ('name_uniq', 'unique(name)', 'Ya existe un tipo de beneficio con ese nombre.'),
    ]
