from odoo.tools.misc import format_date
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.exceptions import UserError


class PaoQaAssessment(models.Model):
    _name = 'pao.qa.assessments'
    _description = 'QA Assessment'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = "assessment_date desc, id desc"

    name = fields.Char(compute='_compute_name', store=True)
    partner_id = fields.Many2one(
        'res.partner',
        string='Auditor',
        ondelete='restrict',
        index=True,
        tracking=True,
        domain=[('ado_is_auditor', '=', True)]
    )
    qa_history_ids = fields.Many2many(
        'pao.qa.assessments',
        string='Assessment History',
        compute='_compute_qa_history_ids',
    )
    first_name = fields.Char(string='First Name')
    last_name = fields.Char(string='Last Name')
    email = fields.Char(string='Email')
    country_id = fields.Many2one('res.country', string='Country')
    assessment_type = fields.Many2one(
        'pao.qa.assessment.type',
        string='Assessment Type',
        tracking=True,
        ondelete='restrict',
    )

    assessment_scope = fields.Many2one(
        'pao.qa.assessment.scope',
        string='Assessment Scope',
        tracking=True,
        ondelete='restrict',
    )

    priority = fields.Many2one(
        'pao.qa.assessment.priority',
        string='Priority',
        tracking=True,
        ondelete='restrict',
    )
    
    scheme = fields.Many2one(
        'pao.qa.assessment.scheme',
        string='Scheme',
        tracking=True,
        ondelete='restrict',
    )

    state = fields.Selection(
        [
            ('not_scheduled', 'Not Scheduled'),
            ('scheduled', 'Scheduled'),
            ('pending_report', 'Pending Report'),
            ('completed', 'Completed'),
        ],
        default='not_scheduled',
        required=True,
        tracking=True,
        index=True,
        group_expand='_group_expand_states',
    )

    assessment_date = fields.Date(
        string='Assessment Date',
        tracking=True,
        help='Actual completion date; required to mark completed.',
    )

    next_evaluation_date = fields.Date(
        string="Next Evaluation Date",
        help=(
            "Calculated from the assessment date and the auditor's "
            "evaluation interval. QA can manually modify this date."
        ),
    )
    
    target_date = fields.Date(
        string='Target Date',
        tracking=True,
        readonly=True,
    )

    assessor = fields.Char(string="Assessor")

    notes = fields.Text(string='Notes')
    ops_notes = fields.Text(string='Ops Notes')

    responsible_id = fields.Many2one('res.users',string='Responsible',domain=[('share', '=', False)], tracking=True,)

    purchase_order_id = fields.Many2one('purchase.order',string='Purchase Order',)

    source = fields.Selection(
        [
            ('manual', 'Manual'),
            ('cron', 'Automatic'),
            ('import', 'Imported'),
        ],
        default='manual',
        readonly=True,
    )

    tracker_year = fields.Char(string='Source Sheet', readonly=True,)

    company_id = fields.Many2one('res.company',default=lambda self: self.env.company,required=True,)

    current_indicator = fields.Selection(
        [('current', 'Currently Viewing')],
        string='',
        compute='_compute_current_indicator',
    )
    
    can_edit_assessment_fields = fields.Boolean(
        compute='_compute_can_edit_assessment_fields',
    )

    @api.depends_context('uid')
    def _compute_can_edit_assessment_fields(self):
        is_qa_user = (
            self.env.user.has_group(
                'pao_qa_assesments_tracker.group_qa_user'
            )
            and not self.env.user.has_group(
                'pao_qa_assesments_tracker.group_qa_manager'
            )
        )

        for record in self:
            record.can_edit_assessment_fields = is_qa_user

    # ---------------------------------------------------------
    # Display fields
    # ---------------------------------------------------------

    def _compute_current_indicator(self):
        for rec in self:
            rec.current_indicator = 'current'
            
    @api.depends('partner_id','partner_id.name','first_name','last_name','assessment_date',
    )
    def _compute_name(self):
        for rec in self:
            auditor_name = (
                rec.partner_id.display_name
                if rec.partner_id
                else ' '.join(
                    filter(None, [rec.first_name, rec.last_name])
                )
            )

            rec.name = '%s - %s' % (
                auditor_name or _('QA Assessment'),
                rec.assessment_date or _('Unscheduled')
            )

    # ---------------------------------------------------------
    # Next evaluation date
    # ---------------------------------------------------------

    def _get_next_evaluation_date(self):
        self.ensure_one()

        if not self.assessment_date or not self.partner_id:
            return False

        interval = self.partner_id.qa_interval_years

        if not interval:
            return False

        return (
            self.assessment_date
            + relativedelta(years=interval)
        )

    # ---------------------------------------------------------
    # Auditor name parsing
    # ---------------------------------------------------------

    def _split_partner_name(self, name):
        """Return the first given name and the first surname.

        Expected contact-name formats:
        - First Last -> First / Last
        - First Middle Last -> First / Last
        - First Middle Surname SecondSurname -> First / Surname

        With an unstructured full name, the importer follows the agreed
        convention that the third token is the first surname whenever
        three or more tokens are present.
        """
        words = (name or '').split()

        if not words:
            return False, False

        if len(words) == 1:
            return words[0], False

        if len(words) == 2:
            return words[0], words[1]

        return words[0], words[2]

    @api.onchange('partner_id')
    def _onchange_partner_id(self):
        if self.partner_id:
            first_name, last_name = self._split_partner_name(
                self.partner_id.name
            )

            self.first_name = first_name
            self.last_name = last_name
            self.email = self.partner_id.email
            self.country_id = self.partner_id.country_id
            self.responsible_id = (
                self.partner_id.qa_responsible_id
            )

    # ---------------------------------------------------------
    # Assessment history
    # ---------------------------------------------------------

    @api.depends('partner_id', 'email')
    def _compute_qa_history_ids(self):
        Assessment = self.env['pao.qa.assessments']

        for rec in self:
            if rec.partner_id:
                domain = [
                    ('partner_id', '=', rec.partner_id.id),
                ]

                history = Assessment.search(
                    domain,
                    order='assessment_date desc, id desc'
                )

            elif rec.email and rec.email.strip():
                domain = [
                    ('partner_id', '=', False),
                    ('email', '=ilike', rec.email.strip()),
                ]

                history = Assessment.search(
                    domain,
                    order='assessment_date desc, id desc'
                )

            else:
                history = rec if rec.id else Assessment

            rec.qa_history_ids = history

    # ---------------------------------------------------------
    # Validations
    # ---------------------------------------------------------

    # @api.constrains('state', 'partner_id')
    # def _check_partner_required_for_state(self):
    #     for rec in self:
    #         if rec.state != 'not_scheduled' and not rec.partner_id:
    #             raise ValidationError(
    #                 _('An Auditor contact is required for this assessment status.')
    #             )
    
    @api.ondelete(at_uninstall=False)
    def _unlink_except_completed_or_cron(self):
        protected_records = self.filtered(
            lambda rec: (
                rec.state == 'completed'
                or rec.source == 'cron'
            )
        )

        if protected_records and not self.env.user.has_group('base.group_system'):
            raise UserError(_(
                "You cannot delete an Assessment that is completed or was created automatically."
        ))
    
    @api.constrains('state', 'partner_id')
    def _check_partner_required_for_state(self):
        # Only the import operation can temporarily create assessments
        # without an auditor, regardless of their imported state.
        if self.env.context.get('allow_import_without_auditor'):
            return

        for rec in self:
            if rec.state != 'not_scheduled' and not rec.partner_id:
                raise ValidationError(
                    _('An Auditor contact is required for this assessment status.')
            )


    @api.constrains('partner_id','first_name','last_name','email','country_id',
    )
    def _check_auditor_and_contact_info(self):
        for rec in self:
            if rec.partner_id:
                if not rec.partner_id.ado_is_auditor:
                    raise ValidationError(
                        _('Only contacts marked as auditors can have QA assessments.')
                    )

            else:
                missing_fields = []

                if not rec.first_name:
                    missing_fields.append(_('First Name'))

                if not rec.last_name:
                    missing_fields.append(_('Last Name'))

                if not rec.email:
                    missing_fields.append(_('Email'))

                if not rec.country_id:
                    missing_fields.append(_('Country'))

                if missing_fields:
                    raise ValidationError(
                        _(
                            'When no Auditor contact is selected, the following '
                            'fields are required: %s'
                        ) % ', '.join(missing_fields)
                    )

    @api.constrains('state', 'assessment_date')
    def _check_completion_date(self):
        for rec in self:
            if rec.state == 'completed' and not rec.assessment_date:
                raise ValidationError(
                    _('A completed assessment requires an actual assessment date.')
                )
                
    def action_set_scheduled(self):
        self.write({'state': 'scheduled'})


    def action_set_pending_report(self):
        self.write({'state': 'pending_report'})


    def action_set_completed(self):
        self.write({'state': 'completed'})


    def action_revert_to_pending_report(self):
        self.write({'state': 'pending_report'})
        
    
    
    def _sync_from_purchase_order(self):
        odoo_bot = self.env.ref('base.user_root')

        for rec in self:
            po = rec.purchase_order_id
            if not po:
                continue

            is_confirmed = (
                (po.ac_audit_status.name or '').strip().casefold()
                in ('confirmada', 'confirmed')
            )

            # Get the first purchase order line.
            first_line = po.order_line[:1]

            service_start_date = (
                first_line.service_start_date
                if first_line
                else False
            )

            can_schedule = is_confirmed and bool(service_start_date)

            # Not Scheduled: automatically schedule if the PO qualifies.
            if rec.state == 'not_scheduled':
                if not can_schedule:
                    continue

                rec.with_user(odoo_bot).with_context(
                    tracking_disable=True
                ).write({
                    'assessment_date': service_start_date,
                    'state': 'scheduled',
                })

                formatted_date = format_date(rec.env, service_start_date)

                rec.message_post(
                    body_is_html=True,
                    author_id=odoo_bot.partner_id.id,
                    body=_(
                        'Assessment automatically scheduled from Purchase Order '
                        '<b>%s</b>.<br/>'
                        'Assessment date set to <b>%s</b>.'
                    ) % (
                        po.name,
                        formatted_date,
                    )
                )

            # Scheduled: keep synchronized with the PO.
            elif rec.state == 'scheduled':
                if can_schedule:
                    if rec.assessment_date == service_start_date:
                        continue

                    rec.with_user(odoo_bot).with_context(
                        tracking_disable=True
                    ).write({
                        'assessment_date': service_start_date,
                    })

                    formatted_date = format_date(rec.env, service_start_date)

                    rec.message_post(
                        body_is_html=True,
                        author_id=odoo_bot.partner_id.id,
                        body=_(
                            'Assessment date automatically updated from '
                            'Purchase Order <b>%s</b>.<br/>'
                            'New assessment date: <b>%s</b>.'
                        ) % (
                            po.name,
                            formatted_date,
                        )
                    )

                else:
                    rec.with_user(odoo_bot).with_context(
                        tracking_disable=True
                    ).write({
                        'assessment_date': False,
                        'state': 'not_scheduled',
                    })

                    rec.message_post(
                        body_is_html=True,
                        author_id=odoo_bot.partner_id.id,
                        body=_(
                            'Assessment scheduling reverted because Purchase '
                            'Order <b>%s</b> is no longer confirmed or has no '
                            'service start date.<br/>'
                            'Status changed to <b>Not Scheduled</b> and '
                            'assessment date cleared.'
                        ) % po.name
                    )



    # ---------------------------------------------------------
    # Create
    # ---------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)

        for record, vals in zip(records, vals_list):
            if (
                record.assessment_date
                and 'next_evaluation_date' not in vals
            ):
                # Bypass the custom write protection because this
                # is an internal calculation during record creation.
                super(PaoQaAssessment, record).write({
                    'next_evaluation_date':
                        record._get_next_evaluation_date(),
                })

            # Use the contact's configured responsible if none
            # was explicitly provided.
            if (
                record.partner_id
                and not record.responsible_id
                and record.partner_id.qa_responsible_id
            ):
                super(PaoQaAssessment, record).write({
                    'responsible_id':
                        record.partner_id.qa_responsible_id.id,
                })

        records._subscribe_relevant_users()

        records.mapped('partner_id')._qa_recompute_next_date()

        return records

    # ---------------------------------------------------------
    # Write
    # ---------------------------------------------------------

    def write(self, vals):

        # Completed assessments cannot be modified.
        # The only permitted operation is reverting their state.
        #
        # Preserve this protection exactly as in the current model.

        for rec in self:
            if rec.state == 'completed':
                # Allow assigning an auditor to an imported completed
                # assessment that originally had no matching contact.
                is_imported_auditor_assignment = (
                    set(vals.keys()) == {'partner_id'}
                    and rec.source == 'import'
                    and not rec.partner_id
                    and bool(vals.get('partner_id'))
                )

                if is_imported_auditor_assignment:
                    continue

                if set(vals.keys()) != {'state'} or vals.get('state') == 'completed':
                    raise ValidationError(
                        _('Completed assessments cannot be modified. '
                        'Revert the status first.')
                    )


        old_partners = self.mapped('partner_id')

        result = super().write(vals)

        if 'purchase_order_id' in vals:
            self._sync_from_purchase_order()

        
        # Complete pending activities when the assessment is completed.
        if vals.get('state') == 'completed':
            activities = self.env['mail.activity'].search([
                ('res_model', '=', 'pao.qa.assessments'),
                ('res_id', 'in', self.ids),
                ('activity_type_id', '=', self.env.ref(
                    'mail.mail_activity_data_todo'
                ).id),
                ('active', '=', True),
            ])

            if activities:
                activities.action_feedback(
                    feedback=_('Assessment completed.')
                )

        if {'partner_id', 'responsible_id'} & set(vals):
            self._subscribe_relevant_users()

        # When an assessment becomes completed, disable the manual
        # next-date mode on its auditor contact.
        #
        # The contact will then calculate the next date using the
        # actual completion date and its current interval.
        
        new_partners = self.mapped('partner_id')

        if vals.get('state') == 'completed':
            manual_partners = new_partners.filtered(
                'qa_use_manual_next_date'
            )

            if manual_partners:
                manual_partners.write({
                    'qa_use_manual_next_date': False,
                })

        # Update the individual assessment's next evaluation date
        # when its assessment date or auditor changes.
        #
        # Bypass the custom write protection for this internal update.

        if (
            {'assessment_date', 'partner_id', 'state'} & set(vals)
            and 'next_evaluation_date' not in vals
        ):
            for record in self:
                super(PaoQaAssessment, record).write({
                    'next_evaluation_date':
                        record._get_next_evaluation_date(),
                })

        # Recalculate both the old and new auditor contacts.
        if {
            'partner_id',
            'state',
            'assessment_date',
        } & set(vals):
            (old_partners | new_partners)._qa_recompute_next_date()

        return result

    # ---------------------------------------------------------
    # Unlink
    # ---------------------------------------------------------

    def unlink(self):
        partners = self.mapped('partner_id')

        result = super().unlink()

        partners._qa_recompute_next_date()

        return result

    # ---------------------------------------------------------
    # Notifications
    # ---------------------------------------------------------

    def _subscribe_relevant_users(self):
        for rec in self:
            users = (
                rec.responsible_id
                | rec.partner_id.qa_follower_user_ids
            )

            partner_ids = users.mapped('partner_id').ids

            if partner_ids:
                rec.message_subscribe(
                    partner_ids=partner_ids
                )

    # ---------------------------------------------------------
    # Automatic assessment generation
    # ---------------------------------------------------------

    @api.model
    def _cron_generate_due_assessments(self):
        today = fields.Date.context_today(self)

        partners = self.env['res.partner'].search([
            ('ado_is_auditor', '=', True),
            ('qa_next_assessment_date', '!=', False),
        ])

        for partner in partners:

            # Keep the existing requirement that an auditor must
            # have at least one completed assessment.
            last_assessment = self.search([
                ('partner_id', '=', partner.id),
                ('state', '=', 'completed'),
                ('assessment_date', '!=', False),
            ], order='assessment_date desc, id desc', limit=1)

            if not last_assessment:
                continue

            # The contact is now the single source of truth
            # for the next assessment date.
            next_date = partner.qa_next_assessment_date

            if not next_date:
                continue

            # Generate the assessment three months before its target date.
            creation_date = (
                next_date - relativedelta(months=3)
            )

            if creation_date > today:
                continue

            # Do not generate another assessment while one is outstanding.
            outstanding = self.search_count([
                ('partner_id', '=', partner.id),
                ('state', 'in', [
                    'not_scheduled',
                    'scheduled',
                    'pending_report',
                ]),
            ])

            if outstanding:
                continue

            rec = self.create({
                'partner_id': partner.id,
                'target_date': next_date,

                # Auditor information
                'first_name': last_assessment.first_name,
                'last_name': last_assessment.last_name,
                'email': last_assessment.email,
                'country_id': last_assessment.country_id.id or False,

                # Assessment configuration
                'assessment_type': last_assessment.assessment_type,
                'assessment_scope': last_assessment.assessment_scope,
                'priority': last_assessment.priority,
                'assessor': last_assessment.assessor or False,

                # Assignment and status
                'responsible_id': (
                    partner.qa_responsible_id.id or False
                ),
                'state': 'not_scheduled',
                'source': 'cron',
            })

            users = (
                partner.qa_responsible_id
                | partner.qa_follower_user_ids
            )

            for user in users:
                formatted_date = format_date(
                    rec.with_user(user).env,
                    next_date,
                )

                rec.activity_schedule(
                    'mail.mail_activity_data_todo',
                    user_id=user.id,
                    summary=_('New QA assessment due'),
                    note=_('QA assessment target date: %s') % formatted_date,
                )

            formatted_date = format_date(self.env, next_date)

            rec.message_post(
                body=_(
                    'QA assessment generated automatically. '
                    'Next evaluation date: %s'
                ) % formatted_date
            )

    # ---------------------------------------------------------
    # Kanban state order
    # ---------------------------------------------------------

    @api.model
    def _group_expand_states(self, states, domain, order):
        return [
            'not_scheduled',
            'scheduled',
            'pending_report',
            'completed',
        ]
