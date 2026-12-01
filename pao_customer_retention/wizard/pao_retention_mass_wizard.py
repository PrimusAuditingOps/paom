# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PaoRetentionMassWizard(models.TransientModel):
    _name = 'pao.retention.mass.wizard'
    _description = 'Asignación masiva de beneficios'

    partner_ids = fields.Many2many(
        'res.partner', string='Clientes', domain=[('is_company', '=', True)])
    type_id = fields.Many2one(
        'pao.retention.benefit.type', string='Tipo', required=True)
    use_product = fields.Boolean(related='type_id.use_product')
    product_id = fields.Many2one(
        'product.product', string='Producto',
        domain=[('detailed_type', '=', 'product')])
    name = fields.Char(string='Nombre')
    date = fields.Date(string='Fecha', required=True, default=fields.Date.context_today)
    quantity = fields.Float(string='Cantidad por cliente', required=True, default=1.0)
    currency_id = fields.Many2one(
        'res.currency', default=lambda self: self.env.company.currency_id)
    price_unit = fields.Monetary(string='Precio unitario')
    user_id = fields.Many2one(
        'res.users', string='Responsable', required=True,
        default=lambda self: self.env.user, domain=[('share', '=', False)])
    note = fields.Text(string='Observaciones')

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        # Al abrirlo desde la lista de contactos, tomar las empresas marcadas.
        if self.env.context.get('active_model') == 'res.partner':
            partners = self.env['res.partner'].browse(self.env.context.get('active_ids', []))
            values['partner_ids'] = [(6, 0, partners.filtered('is_company').ids)]
        return values

    def action_create_benefits(self):
        self.ensure_one()
        if not self.partner_ids:
            raise UserError(_('Selecciona al menos un cliente.'))
        if self.use_product and not self.product_id:
            raise UserError(_('Selecciona el producto.'))
        if not self.use_product and not self.name:
            raise UserError(_('Captura el nombre del beneficio.'))
        vals_list = []
        for partner in self.partner_ids:
            vals = {
                'partner_id': partner.id,
                'type_id': self.type_id.id,
                'date': self.date,
                'quantity': self.quantity,
                'user_id': self.user_id.id,
                'note': self.note,
            }
            # Con producto, el nombre y el costo los calcula el beneficio.
            if self.use_product:
                vals['product_id'] = self.product_id.id
            else:
                vals.update(name=self.name, price_unit=self.price_unit)
            vals_list.append(vals)
        benefits = self.env['pao.retention.benefit'].create(vals_list)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Beneficios creados en borrador'),
            'res_model': 'pao.retention.benefit',
            'view_mode': 'tree,form',
            'domain': [('id', 'in', benefits.ids)],
            'target': 'current',
        }
