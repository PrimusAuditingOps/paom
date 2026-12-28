from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PaoRecertLostReason(models.Model):
    _name = 'pao.recert.lost.reason'
    _description = 'Recertification lost reason'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    is_other = fields.Boolean(
        string='Ask for a comment',
        help='When the customer picks this reason the bot asks for a short '
             'free comment.')

    @api.ondelete(at_uninstall=False)
    def _unlink_except_used(self):
        used = self.env['pao.recertification'].sudo().search_count(
            [('lost_reason_id', 'in', self.ids)])
        if used:
            raise UserError(_(
                'This reason is used by recertification cases. Archive it '
                'instead of deleting it.'))
