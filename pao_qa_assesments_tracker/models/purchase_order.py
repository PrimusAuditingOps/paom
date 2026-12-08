
from odoo import api, models


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    def write(self, vals):
        result = super().write(vals)

        if 'ac_audit_status' in vals:
            assessments = self.env['pao.qa.assessments'].sudo().search([
                ('purchase_order_id', 'in', self.ids),
                ('state', '=', 'not_scheduled'),
            ])

            assessments._sync_from_purchase_order()

        return result


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)

        # Synchronize when a new line receives a service start date.
        if any('service_start_date' in vals for vals in vals_list):
            orders = lines.mapped('order_id')

            assessments = self.env['pao.qa.assessments'].sudo().search([
                ('purchase_order_id', 'in', orders.ids),
                ('state', '=', 'not_scheduled'),
            ])

            assessments._sync_from_purchase_order()

        return lines

    def write(self, vals):
        result = super().write(vals)

        if 'service_start_date' in vals:
            orders = self.mapped('order_id')

            assessments = self.env['pao.qa.assessments'].sudo().search([
                ('purchase_order_id', 'in', orders.ids),
                ('state', '=', 'not_scheduled'),
            ])

            assessments._sync_from_purchase_order()

        return result
