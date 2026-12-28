from datetime import timedelta

from odoo import api, fields, models

DEFAULT_CONSENT_TEXT = (
    "Acepto recibir por WhatsApp, en el número registrado, recordatorios "
    "sobre el vencimiento de mi certificado y la invitación a iniciar su "
    "recertificación con PAOMX. Puedo dejar de recibirlos en cualquier "
    "momento escribiendo BAJA."
)


class PaoRecertConfig(models.Model):
    _name = 'pao.recert.config'
    _description = 'Recertification reminder settings'
    _rec_name = 'company_id'

    company_id = fields.Many2one(
        'res.company', required=True, index=True,
        default=lambda self: self.env.company)
    abc_category_ids = fields.Many2many(
        'pao.abc.category', string='ABC categories included',
        help='Only customers in these categories receive reminders '
             '(today: B and C).')
    country_id = fields.Many2one(
        'res.country', string='Country',
        default=lambda self: self.env.ref('base.mx', raise_if_not_found=False),
        help='Only customers of this country receive reminders.')
    start_date = fields.Date(
        string='Audit date from',
        help='Only audits with a service start date on or after this date '
             'are taken into account. Use it to leave out audits already '
             'handled manually.')

    consent_text = fields.Text(
        string='Consent text', default=DEFAULT_CONSENT_TEXT,
        help='Text shown on the acceptance page and stored with each '
             'acceptance. Provisional until reviewed by legal.')
    auto_send_consent = fields.Boolean(
        string='Send consent email when a contact is created', default=False)

    validity_months = fields.Integer(
        string='Certificate validity (months)', default=12)
    notice1_days = fields.Integer(
        string='Notice 1: days before expiry', default=120)
    notice2_days = fields.Integer(
        string='Notice 2: days before expiry', default=90)
    fallback_notice1_months = fields.Integer(
        string='Notice 1 without certificate date: months after audit',
        default=9)
    fallback_notice2_days = fields.Integer(
        string='Notice 2 without certificate date: days after audit',
        default=315)
    fallback_expiry_days = fields.Integer(
        string='Expiry without certificate date: days after audit',
        default=405)

    send_hour = fields.Float(
        string='Sending hour (Mexico City)', default=8.0)
    reply_wait_days = fields.Integer(
        string='Days without reply before notice 2', default=5)
    call_wait_days = fields.Integer(
        string='Days without reply after notice 2 before a call', default=3)
    activity_days = fields.Integer(
        string='Activity deadline (business days)', default=5)
    sending_enabled = fields.Boolean(
        string='Automatic sending enabled', default=False,
        help='Master switch of the daily sending task. The manual buttons '
             'of each case do not depend on it.')
    notice1_template_id = fields.Many2one(
        'whatsapp.template', string='Notice 1 template',
        domain="[('model', '=', 'pao.recertification'), ('status', '=', 'approved')]")
    notice2_template_id = fields.Many2one(
        'whatsapp.template', string='Notice 2 template',
        domain="[('model', '=', 'pao.recertification'), ('status', '=', 'approved')]")
    bot_enabled = fields.Boolean(
        string='Bot answers automatically', default=False,
        help='When off, replies only reach the conversation and the case '
             'history; nobody answers automatically.')
    late_grace_days = fields.Integer(
        string='Tolerance for late notices (days)', default=7,
        help='A notice whose date passed more than this many days ago is '
             'not sent automatically; the case is left for manual follow-up.')
    data_alert_days = fields.Integer(
        string='Missing data alert (days before notice 1)', default=30,
        help='When a case still has no accepted contact this many days '
             'before its first notice, an activity is created.')
    responsible_user_id = fields.Many2one(
        'res.users', string='Main responsible',
        domain=[('share', '=', False)],
        help='Receives the activities. The other members of the follow-up '
             'group are notified.')

    _sql_constraints = [
        ('company_unique', 'unique(company_id)',
         'There is already a configuration for this company.'),
    ]

    @api.model
    def _get_config(self, company=None):
        """Return the settings of the company, or a non saved record with the
        default values if none was created yet."""
        company = company or self.env.company
        config = self.search([('company_id', '=', company.id)], limit=1)
        return config or self.new({'company_id': company.id})

    def _add_business_days(self, start, days):
        """Add business days (Monday to Friday). Holidays are not considered."""
        current = start
        remaining = days
        while remaining > 0:
            current += timedelta(days=1)
            if current.weekday() < 5:
                remaining -= 1
        return current

    def action_run_now(self):
        for config in self:
            self.env['pao.recertification']._cron_daily(
                companies=config.company_id)
        return True
