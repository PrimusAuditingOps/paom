from odoo import fields, models


class ServicereferralagreementRegistrynumber(models.Model):
    _inherit = 'servicereferralagreement.registrynumber'

    recert_contact_ids = fields.One2many(
        'pao.recert.contact', 'registrynumber_id',
        string='Reminder contacts')
