# -*- coding: utf-8 -*-
from odoo import _, api, fields, models

# Solo campos sin columna en res_partner (one2many y calculados sin guardar).
RETENTION_GROUP = 'sales_team.group_sale_salesman_all_leads'


class ResPartner(models.Model):
    _inherit = 'res.partner'

    retention_benefit_ids = fields.One2many(
        'pao.retention.benefit', 'partner_id', string='Beneficios',
        groups=RETENTION_GROUP)
    retention_currency_id = fields.Many2one(
        'res.currency', compute='_compute_retention_total', groups=RETENTION_GROUP)
    retention_amount_total = fields.Monetary(
        string='Total invertido', currency_field='retention_currency_id',
        compute='_compute_retention_total', groups=RETENTION_GROUP)

    @api.depends('retention_benefit_ids.state', 'retention_benefit_ids.amount_total')
    @api.depends_context('company')
    def _compute_retention_total(self):
        company = self.env.company
        for partner in self:
            benefits = partner.retention_benefit_ids.filtered(
                lambda b: b.state == 'delivered' and b.company_id == company)
            partner.retention_currency_id = company.currency_id
            partner.retention_amount_total = sum(benefits.mapped('amount_total'))

    def action_add_retention_benefit(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Agregar beneficio'),
            'res_model': 'pao.retention.benefit',
            'view_mode': 'form',
            'views': [(self.env.ref('pao_customer_retention.pao_retention_benefit_view_form_dialog').id, 'form')],
            'target': 'new',
            'context': {'default_partner_id': self.id},
        }
