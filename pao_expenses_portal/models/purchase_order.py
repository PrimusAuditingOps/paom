from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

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
