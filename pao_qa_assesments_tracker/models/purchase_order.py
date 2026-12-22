from odoo import api, fields, models


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    qa_assessment_ids = fields.One2many(
        comodel_name='pao.qa.assessments',
        inverse_name='purchase_order_id',
        string='QA Assessments',
    )

    qa_assessment_count = fields.Integer(
        string='QA Assessments',
        compute='_compute_qa_assessment_count',
    )

    @api.depends('qa_assessment_ids')
    def _compute_qa_assessment_count(self):
        for order in self:
            order.qa_assessment_count = len(order.qa_assessment_ids)

    def action_view_qa_assessments(self):
        self.ensure_one()

        return {
            'type': 'ir.actions.act_window',
            'name': 'QA Assessments',
            'res_model': 'pao.qa.assessments',
            'view_mode': 'list,form',
            'domain': [
                ('purchase_order_id', '=', self.id),
            ],
            'context': {
                'default_purchase_order_id': self.id,
            },
        }

    def write(self, vals):
        result = super().write(vals)

        if 'ac_audit_status' in vals:
            assessments = self.env['pao.qa.assessments'].sudo().search([
                ('purchase_order_id', 'in', self.ids),
                ('state', 'in', ['not_scheduled', 'scheduled']),
            ])

            assessments._sync_from_purchase_order()

        return result


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)

        if any('service_start_date' in vals for vals in vals_list):
            orders = lines.mapped('order_id')

            assessments = self.env['pao.qa.assessments'].sudo().search([
                ('purchase_order_id', 'in', orders.ids),
                ('state', 'in', ['not_scheduled', 'scheduled']),
            ])

            assessments._sync_from_purchase_order()

        return lines

    def write(self, vals):
        result = super().write(vals)

        if 'service_start_date' in vals:
            orders = self.mapped('order_id')

            assessments = self.env['pao.qa.assessments'].sudo().search([
                ('purchase_order_id', 'in', orders.ids),
                ('state', 'in', ['not_scheduled', 'scheduled']),
            ])

            assessments._sync_from_purchase_order()

        return result
