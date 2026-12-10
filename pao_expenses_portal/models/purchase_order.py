from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
from odoo.tools import format_date

class PurchaseOrderReportInherit(models.Model):

    _inherit="purchase.order"
    
    sheet_id = fields.Many2one('hr.expense.sheet', string='Expense Report', default=None) # NOT IN USE
    
    expense_sheet_ids = fields.Many2many(
        'hr.expense.sheet',
        'hr_expense_sheet_purchase_order_rel',
        'purchase_order_id',
        'sheet_id',
        string='Expense Reports',
        copy=False,
    )
    
    def _get_portal_expense_label(self):
        self.ensure_one()
        order = self.sudo()
        detail = (order.partner_ref or '').strip()
        if not detail:
            organizations = ', '.join(filter(None, order.order_line.mapped('organization_id.name')))
            registrations = ', '.join(filter(None, order.order_line.mapped('registrynumber_id.name')))
            deadline = ''
            if order.date_order:
                local_date = fields.Datetime.context_timestamp(self, order.date_order)
                deadline = format_date(self.env, local_date.date())
            detail = ' - '.join(filter(None, [organizations, registrations, deadline]))
        return '%s (%s)' % (order.name, detail) if detail else order.name
