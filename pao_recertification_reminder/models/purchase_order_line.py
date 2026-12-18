from odoo import api, fields, models


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    pao_cert_status = fields.Selection([
        ('pending', 'Pending'),
        ('certified', 'Certified'),
        ('not_certified', 'Not certified'),
    ], string='Certification status', copy=False,
        help='Captured by Quality once the certification decision is known. '
             'Empty is treated as pending.')
    pao_cert_date = fields.Date(string='Certificate date', copy=False)

    def write(self, vals):
        result = super().write(vals)
        if 'pao_cert_status' in vals or 'pao_cert_date' in vals:
            cases = self.env['pao.recertification'].sudo().search([
                ('purchase_line_id', 'in', self.ids),
                ('state', 'in', ('scheduled', 'skipped')),
            ])
            for case in cases:
                line = case.purchase_line_id
                case.write({
                    'cert_status': line.pao_cert_status or 'pending',
                    'cert_date': line.pao_cert_date,
                })
        return result
