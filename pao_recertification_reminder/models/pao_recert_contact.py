import logging
import re
import secrets

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

CONSENT_STATES = [
    ('pending', 'Pending'),
    ('accepted', 'Accepted'),
    ('declined', 'Declined'),
    ('optout', 'Opted out'),
]
CONSENT_MEDIA = [
    ('email_link', 'Email link'),
    ('phone', 'Phone call'),
    ('contract', 'Contract or form'),
    ('other', 'Other'),
]


class PaoRecertContact(models.Model):
    _name = 'pao.recert.contact'
    _description = 'Reminder contact'
    _inherit = ['mail.thread']
    _order = 'registrynumber_id, name'

    name = fields.Char(string='Contact name', required=True, tracking=True)
    registrynumber_id = fields.Many2one(
        'servicereferralagreement.registrynumber',
        string='Registration number', required=True, index=True,
        ondelete='cascade', tracking=True)
    organization_id = fields.Many2one(
        related='registrynumber_id.organization_id', store=True)
    scheme_id = fields.Many2one(
        related='registrynumber_id.scheme_id', store=True)
    company_id = fields.Many2one(
        'res.company', required=True, index=True,
        default=lambda self: self.env.company)
    mobile = fields.Char(
        string='WhatsApp mobile', required=True, tracking=True,
        help='International format, for example +52 55 1234 5678.')
    email = fields.Char(string='Email', tracking=True)
    active = fields.Boolean(default=True)

    consent_state = fields.Selection(
        CONSENT_STATES, string='Consent', default='pending',
        required=True, tracking=True, copy=False)
    consent_date = fields.Datetime(
        string='Consent date', readonly=True, copy=False)
    consent_medium = fields.Selection(
        CONSENT_MEDIA, string='Consent medium', readonly=True, copy=False)
    consent_user_id = fields.Many2one(
        'res.users', string='Consent captured by', readonly=True, copy=False)
    consent_note = fields.Char(string='Consent note', copy=False)
    optout_date = fields.Datetime(
        string='Opt-out date', readonly=True, copy=False)
    consent_token = fields.Char(
        readonly=True, copy=False, index=True)

    _sql_constraints = [
        ('registry_mobile_unique', 'unique(registrynumber_id, mobile)',
         'This mobile number is already registered for this registration '
         'number.'),
    ]

    @api.constrains('mobile')
    def _check_mobile(self):
        for rec in self:
            number = re.sub(r'[\s\-().]', '', rec.mobile or '')
            if not re.fullmatch(r'\+\d{10,15}', number):
                raise ValidationError(_(
                    'The mobile number must be in international format, '
                    'for example +52 55 1234 5678.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault('consent_token', secrets.token_urlsafe(24))
        records = super().create(vals_list)
        for rec in records.filtered('email'):
            config = self.env['pao.recert.config']._get_config(rec.company_id)
            if config.auto_send_consent:
                try:
                    rec.action_send_consent_email()
                except Exception:  # never block the creation of the contact
                    _logger.exception(
                        'Consent email could not be sent to contact %s', rec.id)
        records._reevaluate_cases()
        return records

    def write(self, vals):
        result = super().write(vals)
        if {'consent_state', 'active', 'registrynumber_id'} & set(vals):
            self._reevaluate_cases()
        return result

    def _reevaluate_cases(self):
        """A change in a contact or its consent can unblock (or block) the
        cases of its registration number."""
        cases = self.env['pao.recertification'].sudo().search([
            ('registrynumber_id', 'in', self.registrynumber_id.ids),
            ('state', 'in', ('scheduled', 'skipped')),
        ])
        for case in cases:
            config = self.env['pao.recert.config']._get_config(case.company_id)
            case.with_context(recert_no_eval=True)._evaluate_readiness(config)

    def action_register_acceptance(self):
        """Opens the wizard-less quick capture: marks accepted by phone.

        The medium can be changed afterwards in the form; the email link
        flow will set its own medium in a later phase."""
        for rec in self:
            rec.write({
                'consent_state': 'accepted',
                'consent_date': fields.Datetime.now(),
                'consent_medium': rec.consent_medium or 'phone',
                'consent_user_id': self.env.user.id,
                'optout_date': False,
            })
            rec.message_post(body=_(
                'Consent registered by %(user)s.', user=self.env.user.name))

    def action_register_decline(self):
        for rec in self:
            rec.write({
                'consent_state': 'declined',
                'consent_date': fields.Datetime.now(),
                'consent_user_id': self.env.user.id,
            })

    def action_register_optout(self):
        for rec in self:
            rec.write({
                'consent_state': 'optout',
                'optout_date': fields.Datetime.now(),
            })
            rec.message_post(body=_('The contact opted out of reminders.'))
            self.env['pao.recertification'].sudo().search([
                ('contact_id', '=', rec.id),
                ('state', 'in', ('scheduled', 'skipped', 'notice1_sent',
                                 'waiting_info', 'notice2_sent', 'no_response')),
            ]).write({'state': 'optout'})

    def action_reset_pending(self):
        self.write({
            'consent_state': 'pending',
            'consent_date': False,
            'consent_medium': False,
            'consent_user_id': False,
            'optout_date': False,
            'consent_ip': False,
            'consent_user_agent': False,
            'consent_text_snapshot': False,
            'consent_token': secrets.token_urlsafe(24),
        })

    consent_email_sent_on = fields.Datetime(
        string='Consent email sent on', readonly=True, copy=False)
    consent_ip = fields.Char(string='Consent IP', readonly=True, copy=False)
    consent_user_agent = fields.Char(
        string='Consent browser', readonly=True, copy=False)
    consent_text_snapshot = fields.Text(
        string='Accepted text', readonly=True, copy=False)

    def _get_consent_url(self):
        self.ensure_one()
        return '%s/recertification/consent/%s/%s' % (
            self.get_base_url(), self.id, self.consent_token)

    def action_send_consent_email(self):
        template = self.env.ref(
            'pao_recertification_reminder.mail_template_recert_consent')
        for rec in self:
            if not rec.email:
                raise UserError(_(
                    'Contact "%(name)s" has no email address.', name=rec.name))
            if rec.consent_state != 'pending':
                raise UserError(_(
                    'Contact "%(name)s" already answered. Set it back to '
                    'pending to send a new request.', name=rec.name))
            template.send_mail(rec.id, force_send=True)
            rec.consent_email_sent_on = fields.Datetime.now()
            rec.message_post(body=_(
                'Consent email sent to %(email)s.', email=rec.email))

    def _consent_from_link(self, accepted, text, ip, user_agent):
        """Called by the public page. The caller already validated the token."""
        self.ensure_one()
        vals = {
            'consent_state': 'accepted' if accepted else 'declined',
            'consent_date': fields.Datetime.now(),
            'consent_medium': 'email_link',
            'consent_ip': ip,
            'consent_user_agent': (user_agent or '')[:250],
            'consent_text_snapshot': text,
        }
        self.write(vals)
        self.message_post(body=_(
            'The contact %(answer)s the reminders through the email link.',
            answer=_('accepted') if accepted else _('declined')))
