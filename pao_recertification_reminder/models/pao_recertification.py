import logging
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)

STATES = [
    ('scheduled', 'Scheduled'),
    ('notice1_sent', 'Notice 1 sent'),
    ('waiting_info', 'Waiting for information'),
    ('quote_requested', 'Quotation requested'),
    ('call_requested', 'Call requested'),
    ('notice2_sent', 'Notice 2 sent'),
    ('no_response', 'No response, call pending'),
    ('lost', 'Lost'),
    ('optout', 'Opted out'),
    ('skipped', 'Skipped'),
]
CERT_STATUS = [
    ('pending', 'Pending'),
    ('certified', 'Certified'),
    ('not_certified', 'Not certified'),
]


class PaoRecertification(models.Model):
    _name = 'pao.recertification'
    _description = 'Recertification'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'notice1_date, id'

    name = fields.Char(
        required=True, copy=False, readonly=True, default='New')
    company_id = fields.Many2one(
        'res.company', required=True, index=True,
        default=lambda self: self.env.company)
    state = fields.Selection(
        STATES, default='scheduled', required=True, tracking=True,
        index=True, copy=False)
    skip_reason = fields.Char(string='Skip reason', tracking=True)

    partner_id = fields.Many2one(
        'res.partner', string='Customer', index=True, tracking=True)
    organization_id = fields.Many2one(
        'servicereferralagreement.organization', string='Organization',
        index=True)
    registrynumber_id = fields.Many2one(
        'servicereferralagreement.registrynumber',
        string='Registration number', required=True, index=True)
    scheme_id = fields.Many2one(
        related='registrynumber_id.scheme_id', store=True)
    purchase_line_id = fields.Many2one(
        'purchase.order.line', string='Purchase line', index=True,
        ondelete='set null')
    purchase_order_id = fields.Many2one(
        related='purchase_line_id.order_id', store=True)

    audit_date = fields.Date(string='Audit date', required=True, tracking=True)
    cert_status = fields.Selection(
        CERT_STATUS, string='Certification status', default='pending',
        tracking=True)
    cert_date = fields.Date(string='Certificate date', tracking=True)
    expiry_date = fields.Date(
        string='Expiry date', compute='_compute_dates', store=True)
    notice1_date = fields.Date(
        string='Notice 1 date', compute='_compute_dates', store=True)
    notice2_date = fields.Date(
        string='Notice 2 date', compute='_compute_dates', store=True)
    notice1_sent_on = fields.Datetime(string='Notice 1 sent on', copy=False)
    notice2_sent_on = fields.Datetime(string='Notice 2 sent on', copy=False)

    contact_id = fields.Many2one(
        'pao.recert.contact', string='Reminder contact', tracking=True,
        domain="[('registrynumber_id', '=', registrynumber_id)]")
    consent_state = fields.Selection(related='contact_id.consent_state')
    responsible_id = fields.Many2one(
        'res.users', string='Responsible', tracking=True,
        domain=[('share', '=', False)])
    sale_order_id = fields.Many2one(
        'sale.order', string='Quotation', copy=False, tracking=True)
    lost_reason = fields.Selection([
        ('price', 'Price'),
        ('dates', 'Dates or availability'),
        ('scope', 'Scope or scheme change'),
        ('other_body', 'Another certification body'),
        ('closed', 'Operation closed or paused'),
        ('not_needed', 'No longer needed'),
        ('other', 'Other'),
    ], string='Lost reason', tracking=True)
    notes = fields.Text()
    data_activity_created = fields.Boolean(copy=False)

    _sql_constraints = [
        ('registry_audit_unique', 'unique(registrynumber_id, audit_date)',
         'A recertification already exists for this registration number '
         'and audit date.'),
    ]

    @api.depends('audit_date', 'cert_status', 'cert_date', 'company_id')
    def _compute_dates(self):
        config_model = self.env['pao.recert.config']
        for rec in self:
            expiry = notice1 = notice2 = False
            cfg = config_model._get_config(rec.company_id)
            if rec.cert_status == 'not_certified':
                pass
            elif rec.cert_status == 'certified' and rec.cert_date:
                expiry = rec.cert_date + relativedelta(
                    months=cfg.validity_months)
                notice1 = expiry - timedelta(days=cfg.notice1_days)
                notice2 = expiry - timedelta(days=cfg.notice2_days)
            elif rec.audit_date:
                expiry = rec.audit_date + timedelta(
                    days=cfg.fallback_expiry_days)
                notice1 = rec.audit_date + relativedelta(
                    months=cfg.fallback_notice1_months)
                notice2 = rec.audit_date + timedelta(
                    days=cfg.fallback_notice2_days)
            rec.expiry_date = expiry
            rec.notice1_date = notice1
            rec.notice2_date = notice2

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'pao.recertification') or 'New'
        return super().create(vals_list)

    @api.onchange('registrynumber_id')
    def _onchange_registrynumber_id(self):
        for rec in self:
            rec.organization_id = rec.registrynumber_id.organization_id
            rec.contact_id = False

    # ------------------------------------------------------------------
    # Generation and evaluation (daily task)
    # ------------------------------------------------------------------
    @api.model
    def _cron_daily(self, companies=None):
        configs = self.env['pao.recert.config'].search(
            [('company_id', 'in', (companies or self.env['res.company'].search([])).ids)])
        for config in configs:
            self = self.with_company(config.company_id)
            self._generate_cases(config)
            self._sync_and_evaluate(config)
        return True

    @api.model
    def _partner_matches(self, partner, config):
        """B/C category and country of the customer."""
        commercial = partner.commercial_partner_id
        category = partner.categoria_abc_id or commercial.categoria_abc_id
        if not category or category not in config.abc_category_ids:
            return False
        country = partner.country_id or commercial.country_id
        return bool(config.country_id and country == config.country_id)

    @api.model
    def _generate_cases(self, config):
        if not config.start_date or not config.abc_category_ids:
            _logger.info(
                'Recertification: company %s has no start date or no ABC '
                'categories, no case generated.', config.company_id.display_name)
            return 0
        lines = self.env['purchase.order.line'].search([
            ('company_id', '=', config.company_id.id),
            ('service_start_date', '>=', config.start_date),
            ('registrynumber_id', '!=', False),
            ('organization_id', '!=', False),
            ('order_id.state', '!=', 'cancel'),
        ], order='service_start_date, id')
        existing = {
            (rec.registrynumber_id.id, rec.audit_date)
            for rec in self.search([
                ('company_id', '=', config.company_id.id),
                ('audit_date', '>=', config.start_date)])
        }
        vals_list = []
        for line in lines:
            key = (line.registrynumber_id.id, line.service_start_date)
            if key in existing:
                continue
            partner = line.order_id.sale_order_id.partner_id
            if not partner or not self._partner_matches(partner, config):
                continue
            existing.add(key)
            vals_list.append({
                'company_id': config.company_id.id,
                'partner_id': partner.id,
                'organization_id': line.organization_id.id,
                'registrynumber_id': line.registrynumber_id.id,
                'purchase_line_id': line.id,
                'audit_date': line.service_start_date,
                'cert_status': line.pao_cert_status or 'pending',
                'cert_date': line.pao_cert_date,
                'responsible_id': config.responsible_user_id.id,
            })
        for start in range(0, len(vals_list), 200):
            self.create(vals_list[start:start + 200])
        _logger.info('Recertification: %s cases created for company %s.',
                     len(vals_list), config.company_id.display_name)
        return len(vals_list)

    @api.model
    def _sync_and_evaluate(self, config):
        cases = self.search([
            ('company_id', '=', config.company_id.id),
            ('state', 'in', ('scheduled', 'skipped')),
        ])
        for case in cases:
            line = case.purchase_line_id
            if line:
                case.write({
                    'cert_status': line.pao_cert_status or 'pending',
                    'cert_date': line.pao_cert_date,
                })
        cases._compute_dates()
        cases._evaluate_readiness(config)

    def _pick_contact(self):
        self.ensure_one()
        contacts = self.registrynumber_id.recert_contact_ids.filtered('active')
        for state in ('accepted', 'pending'):
            found = contacts.filtered(lambda c: c.consent_state == state)
            if found:
                return found[0]
        return contacts[:1]

    def _get_block_reason(self):
        """Reason why this case cannot receive a notice, or False."""
        self.ensure_one()
        if self.cert_status == 'not_certified':
            return _('Not certified')
        contact = self.contact_id
        if not contact:
            return _('No reminder contact')
        if contact.consent_state == 'optout':
            return _('The contact opted out')
        if contact.consent_state == 'declined':
            return _('The contact declined the reminders')
        if contact.consent_state != 'accepted':
            return _('Consent pending')
        return False

    def _evaluate_readiness(self, config):
        today = fields.Date.context_today(self)
        for case in self:
            if not case.contact_id or case.contact_id.consent_state != 'accepted':
                picked = case._pick_contact()
                if picked != case.contact_id:
                    case.contact_id = picked
            reason = case._get_block_reason()
            case.write({
                'state': 'skipped' if reason else 'scheduled',
                'skip_reason': reason or False,
            })
            case._schedule_data_activity(config, reason, today)

    def _schedule_data_activity(self, config, reason, today):
        self.ensure_one()
        missing_data = reason and self.cert_status != 'not_certified' and (
            not self.contact_id or self.contact_id.consent_state == 'pending')
        if (not missing_data or self.data_activity_created
                or not self.notice1_date or not config.responsible_user_id
                or self.notice1_date > today + timedelta(days=config.data_alert_days)):
            return
        self.activity_schedule(
            'mail.mail_activity_data_todo',
            date_deadline=config._add_business_days(today, config.activity_days),
            user_id=config.responsible_user_id.id,
            summary=_('Complete the reminder contact or its consent'),
            note=reason,
        )
        self.data_activity_created = True
