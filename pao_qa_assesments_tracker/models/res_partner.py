
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # ---------------------------------------------------------
    # QA Assessments
    # ---------------------------------------------------------

    qa_assessment_ids = fields.One2many(
        'pao.qa.assessments',
        'partner_id',
        string='QA Assessments',
    )
    qa_assessment_count = fields.Integer(
        compute='_compute_qa_assessment_count',
    )

    # ---------------------------------------------------------
    # Auditor configuration
    # ---------------------------------------------------------

    qa_auditor_type = fields.Selection(
        [
            ('first_time', 'First Time'),
            ('continuing', 'Continuing'),
        ],
        string='QA Auditor Type',
        default='first_time',
    )

    qa_use_custom_interval = fields.Boolean(
        string='Use Custom Interval',
        default=False,
    )

    qa_interval_years = fields.Integer(
        string='Interval (Years)',
        default=2,
    )

    # ---------------------------------------------------------
    # Assessment dates
    # ---------------------------------------------------------

    qa_last_assessment_date = fields.Date(
        compute='_compute_qa_last_date',
        store=True,
        string='Last Completed QA Assessment',
    )

    qa_use_manual_next_date = fields.Boolean(
        string='Set Next Assessment Date Manually',
        default=False,
    )

    qa_next_assessment_date = fields.Date(
        string='Next QA Assessment Date',
    )

    # ---------------------------------------------------------
    # Notifications
    # ---------------------------------------------------------

    qa_responsible_id = fields.Many2one(
        'res.users',
        string='QA Responsible',
        domain=[('share', '=', False)],
    )

    qa_follower_user_ids = fields.Many2many(
        'res.users',
        'pao_qa_partner_follower_rel',
        'partner_id',
        'user_id',
        string='QA Notification Users',
        domain=[('share', '=', False)],
    )

    # ---------------------------------------------------------
    # Default interval
    # ---------------------------------------------------------

    def _qa_get_default_interval(self):
        self.ensure_one()

        return (
            2 if self.qa_auditor_type == 'first_time' else 5
        )

    @api.onchange('qa_auditor_type')
    def _onchange_qa_auditor_type(self):
        for partner in self:
            if not partner.qa_use_custom_interval:
                partner.qa_interval_years = (
                    partner._qa_get_default_interval()
                )

    @api.onchange('qa_use_custom_interval')
    def _onchange_qa_use_custom_interval(self):
        for partner in self:
            if not partner.qa_use_custom_interval:
                partner.qa_interval_years = (
                    partner._qa_get_default_interval()
                )

    @api.onchange('qa_interval_years')
    def _onchange_qa_interval_years(self):
        for partner in self:
            if not partner.qa_use_manual_next_date:
                partner.qa_next_assessment_date = (
                    partner._qa_get_calculated_next_date()
                )

    # ---------------------------------------------------------
    # Next assessment date calculation
    # ---------------------------------------------------------

    def _qa_get_calculated_next_date(self):
        self.ensure_one()

        if (
            not self.qa_last_assessment_date
            or not self.qa_interval_years
        ):
            return False

        return (
            self.qa_last_assessment_date
            + relativedelta(years=self.qa_interval_years)
        )

    def _qa_recompute_next_date(self):
        for partner in self:
            if partner.qa_use_manual_next_date:
                continue

            next_date = partner._qa_get_calculated_next_date()

            # Bypass this model's write override because this is
            # an internal calculated update.
            super(ResPartner, partner).write({
                'qa_next_assessment_date': next_date,
            })

    @api.onchange('qa_use_manual_next_date')
    def _onchange_qa_use_manual_next_date(self):
        for partner in self:
            if not partner.qa_use_manual_next_date:
                partner.qa_next_assessment_date = (
                    partner._qa_get_calculated_next_date()
                )

    # ---------------------------------------------------------
    # Create / Write
    # ---------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        prepared_vals_list = []

        for vals in vals_list:
            vals = vals.copy()

            auditor_type = vals.get(
                'qa_auditor_type',
                'first_time',
            )

            use_custom_interval = vals.get(
                'qa_use_custom_interval',
                False,
            )

            if not use_custom_interval:
                vals['qa_interval_years'] = (
                    2 if auditor_type == 'first_time' else 5
                )
            elif 'qa_interval_years' not in vals:
                vals['qa_interval_years'] = (
                    2 if auditor_type == 'first_time' else 5
                )

            prepared_vals_list.append(vals)

        partners = super().create(prepared_vals_list)

        partners._qa_recompute_next_date()

        return partners

    def write(self, vals):
        result = True

        for partner in self:
            partner_vals = vals.copy()

            final_auditor_type = partner_vals.get(
                'qa_auditor_type',
                partner.qa_auditor_type,
            )

            final_custom_interval = partner_vals.get(
                'qa_use_custom_interval',
                partner.qa_use_custom_interval,
            )

            # When custom interval is disabled, the auditor type
            # determines the interval.
            #
            # When custom interval is enabled, changing the auditor
            # type must not modify the custom interval.

            if (
                {
                    'qa_auditor_type',
                    'qa_use_custom_interval',
                    'qa_interval_years',
                } & set(partner_vals)
                and not final_custom_interval
            ):
                partner_vals['qa_interval_years'] = (
                    2 if final_auditor_type == 'first_time' else 5
                )

            result = (
                super(ResPartner, partner).write(partner_vals)
                and result
            )

            # Restore the calculated date when manual mode is disabled.
            #
            # Also recalculate when the effective interval changes.
            if not partner.qa_use_manual_next_date:
                if (
                    'qa_use_manual_next_date' in vals
                    or 'qa_interval_years' in partner_vals
                    or 'qa_next_assessment_date' in vals
                ):
                    partner._qa_recompute_next_date()

        return result

    # ---------------------------------------------------------
    # Last completed assessment
    # ---------------------------------------------------------

    @api.depends(
        'qa_assessment_ids.state',
        'qa_assessment_ids.assessment_date',
    )
    def _compute_qa_last_date(self):
        for partner in self:
            dates = partner.qa_assessment_ids.filtered(
                lambda assessment:
                    assessment.state == 'completed'
                    and assessment.assessment_date
            ).mapped('assessment_date')

            partner.qa_last_assessment_date = (
                max(dates) if dates else False
            )

    # ---------------------------------------------------------
    # Validations
    # ---------------------------------------------------------

    @api.constrains('qa_interval_years')
    def _check_qa_interval_years(self):
        for partner in self:
            if partner.qa_interval_years <= 0:
                raise ValidationError(
                    _('The QA assessment interval must be greater than zero.')
                )

    @api.constrains(
        'qa_use_manual_next_date',
        'qa_next_assessment_date',
        'qa_last_assessment_date',
    )
    def _check_manual_next_date(self):
        for partner in self:
            if partner.qa_use_manual_next_date:
                if not partner.qa_last_assessment_date:
                    raise ValidationError(_(
                        "A previous assessment is required before scheduling "
                        "a manual next assessment date."
                    ))

                if not partner.qa_next_assessment_date:
                    raise ValidationError(_(
                        "You must specify the manual next assessment date."
                    ))

    # ---------------------------------------------------------
    # Assessment count
    # ---------------------------------------------------------

    @api.depends('qa_assessment_ids')
    def _compute_qa_assessment_count(self):
        for partner in self:
            partner.qa_assessment_count = len(
                partner.qa_assessment_ids
            )

    # ---------------------------------------------------------
    # Actions
    # ---------------------------------------------------------

    def action_view_qa_assessments(self):
        self.ensure_one()

        action = self.env.ref(
            'pao_qa_assesments_tracker.action_qa_assessments'
        ).read()[0]

        action['domain'] = [
            ('partner_id', '=', self.id),
        ]

        action['context'] = {
            'default_partner_id': self.id,
        }

        return action
