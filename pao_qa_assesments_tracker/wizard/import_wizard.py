
# -*- coding: utf-8 -*-

import base64
import io
import logging
import re
import unicodedata

from datetime import date, datetime

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel


_logger = logging.getLogger(__name__)


class PaoQaImportWizard(models.TransientModel):
    _name = 'pao.qa.import.wizard'
    _description = 'QA Assessments Import Wizard'

    file = fields.Binary(
        string='Excel File',
        required=True,
    )
    filename = fields.Char(
        string='Filename',
    )

    company_id = fields.Many2one(
        'res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company,
    )

    allowed_company_ids = fields.Many2many(
        'res.company',
        compute='_compute_allowed_company_ids',
    )

    line_ids = fields.One2many(
        'pao.qa.import.wizard.line',
        'wizard_id',
        string='Import Preview',
    )

    analyzed = fields.Boolean(
        default=False,
    )

    total_rows = fields.Integer(
        compute='_compute_totals',
    )
    importable_rows = fields.Integer(
        compute='_compute_totals',
    )
    skipped_rows = fields.Integer(
        compute='_compute_totals',
    )
    error_rows = fields.Integer(
        compute='_compute_totals',
    )

    @api.depends_context('uid')
    def _compute_allowed_company_ids(self):
        allowed = self.env.companies
        for wizard in self:
            wizard.allowed_company_ids = allowed

    @api.depends('line_ids', 'line_ids.skipped', 'line_ids.error_message')
    def _compute_totals(self):
        for wizard in self:
            lines = wizard.line_ids
            wizard.total_rows = len(lines)
            wizard.skipped_rows = len(lines.filtered('skipped'))
            wizard.error_rows = len(
                lines.filtered(lambda line: not line.skipped and line.error_message)
            )
            wizard.importable_rows = len(
                lines.filtered(lambda line: not line.skipped and not line.error_message)
            )

    # ---------------------------------------------------------
    # Normalization helpers
    # ---------------------------------------------------------

    @api.model
    def _normalize_text(self, value):
        """Normalize text for headers and catalog matching."""
        if value is None:
            return ''

        value = str(value).strip().casefold()
        value = unicodedata.normalize('NFKD', value)
        value = ''.join(
            char for char in value
            if not unicodedata.combining(char)
        )
        value = re.sub(r'[^a-z0-9]', '', value)
        return value

    @api.model
    def _normalize_header(self, value):
        return self._normalize_text(value)

    @api.model
    def _is_empty(self, value):
        return value is None or (
            isinstance(value, str) and not value.strip()
        )

    # ---------------------------------------------------------
    # Excel helpers
    # ---------------------------------------------------------

    @api.model
    def _find_header_row(self, worksheet):
        """
        Find the first row containing all required headers.
        The order of columns does not matter.
        """
        required_headers = {
            'firstname',
            'lastname',
            'email',
            'country',
            'assessmenttype',
            'assessmentscope',
            'priority',
            'status',
            'date',
        }

        for row_number, row in enumerate(
            worksheet.iter_rows(min_row=1, max_row=min(10, worksheet.max_row)),
            start=1,
        ):
            headers = {
                self._normalize_header(cell.value)
                for cell in row
                if not self._is_empty(cell.value)
            }

            if required_headers.issubset(headers):
                return row_number

        return False

    @api.model
    def _get_header_map(self, worksheet, header_row):
        """
        Return normalized header -> column index.
        """
        header_map = {}

        for index, cell in enumerate(
            worksheet[header_row],
            start=1,
        ):
            normalized = self._normalize_header(cell.value)

            if normalized:
                header_map[normalized] = index

        return header_map

    @api.model
    def _get_cell_value(self, worksheet, row_number, header_map, header):
        column = header_map.get(self._normalize_header(header))

        if not column:
            return False

        return worksheet.cell(
            row=row_number,
            column=column,
        ).value

    @api.model
    def _parse_date(self, value, workbook_epoch):
        if self._is_empty(value):
            return False

        if isinstance(value, datetime):
            return value.date()

        if isinstance(value, date):
            return value

        if isinstance(value, (int, float)):
            try:
                converted = from_excel(value, workbook_epoch)
                if isinstance(converted, datetime):
                    return converted.date()
                if isinstance(converted, date):
                    return converted
            except (TypeError, ValueError, OverflowError):
                return False

        value = str(value).strip()

        formats = (
            '%Y-%m-%d',
            '%m/%d/%Y',
            '%d/%m/%Y',
            '%m-%d-%Y',
            '%d-%m-%Y',
            '%Y/%m/%d',
        )

        for date_format in formats:
            try:
                return datetime.strptime(value, date_format).date()
            except ValueError:
                continue

        return False

    # ---------------------------------------------------------
    # Catalog and country matching
    # ---------------------------------------------------------

    @api.model
    def _find_catalog_record(self, model_name, value):
        normalized_value = self._normalize_text(value)

        if not normalized_value:
            return False, _('Catalog value is empty.')

        records = self.env[model_name].search([])

        matches = records.filtered(
            lambda record:
                self._normalize_text(record.name) == normalized_value
                or self._normalize_text(record.internal_name) == normalized_value
        )

        if len(matches) == 1:
            return matches, False

        if not matches:
            return False, _(
                'The value "%s" does not exist in catalog %s.'
            ) % (value, model_name)

        return False, _(
            'The value "%s" has multiple matches in catalog %s.'
        ) % (value, model_name)

    @api.model
    def _find_country(self, value):
        if self._is_empty(value):
            return False

        code = str(value).strip().upper()

        if code == 'USA':
            code = 'US'

        return self.env['res.country'].search(
            [('code', '=', code)],
            limit=1,
        )

    # ---------------------------------------------------------
    # Auditor matching
    # ---------------------------------------------------------

    @api.model
    def _find_auditor_candidates(self, first_name, last_name, email):
        """
        Match auditor contacts by exact email and by first/last name
        derived with the assessment model's existing method.
        """
        if not email:
            return self.env['res.partner']

        email_normalized = str(email).strip().casefold()

        partners = self.env['res.partner'].search([
            ('ado_is_auditor', '=', True),
            ('email', 'ilike', email_normalized),
        ])

        assessment_model = self.env['pao.qa.assessments']
        matches = self.env['res.partner']

        for partner in partners:
            if (partner.email or '').strip().casefold() != email_normalized:
                continue

            partner_first, partner_last = (
                assessment_model._split_partner_name(partner.name)
            )

            if (
                self._normalize_text(partner_first)
                == self._normalize_text(first_name)
                and self._normalize_text(partner_last)
                == self._normalize_text(last_name)
            ):
                matches |= partner

        return matches

    # ---------------------------------------------------------
    # Status matching
    # ---------------------------------------------------------

    @api.model
    def _map_status(self, value):
        normalized = self._normalize_text(value)

        if not normalized:
            return 'not_scheduled', False

        if normalized == 'movedto2026tab':
            return False, 'skip'

        mapping = {
            'notscheduled': 'not_scheduled',
            'scheduled': 'scheduled',
            'pendingreport': 'pending_report',
            'completed': 'completed',
        }

        state = mapping.get(normalized)

        if not state:
            return False, _(
                'Unrecognized status: "%s".'
            ) % value

        return state, False

    # ---------------------------------------------------------
    # Analyze workbook
    # ---------------------------------------------------------

    def action_analyze(self):
        self.ensure_one()

        if not self.file:
            raise UserError(_('Please upload an Excel file.'))

        if not self.company_id:
            raise UserError(_('Please select a company.'))

        if self.company_id not in self.env.companies:
            raise UserError(
                _('You do not have access to the selected company.')
            )

        try:
            file_content = base64.b64decode(self.file)
            workbook = load_workbook(
                io.BytesIO(file_content),
                data_only=True,
                read_only=False,
            )
        except Exception as error:
            _logger.exception('Unable to read QA import workbook')
            raise UserError(
                _('The uploaded file could not be read as an Excel workbook.')
            ) from error

        self.line_ids.unlink()

        line_values = []
        valid_sheets = 0

        for worksheet in workbook.worksheets:
            header_row = self._find_header_row(worksheet)

            # Ignore sheets that do not have the required structure.
            if not header_row:
                continue

            valid_sheets += 1
            header_map = self._get_header_map(
                worksheet,
                header_row,
            )

            for row_number in range(header_row + 1, worksheet.max_row + 1):
                values = {}

                for header in (
                    'First Name',
                    'Last Name',
                    'Email',
                    'Country',
                    'Assessment Type',
                    'Assessment Scope',
                    'Priority',
                    'Status',
                    'Date',
                    'Assessor',
                    'Notes',
                    'Ops Notes',
                ):
                    values[header] = self._get_cell_value(
                        worksheet,
                        row_number,
                        header_map,
                        header,
                    )

                # Ignore completely empty rows.
                if all(self._is_empty(value) for value in values.values()):
                    continue

                status, status_error = self._map_status(
                    values['Status']
                )

                # Moved to 2026 tab: ignore the complete row.
                if status_error == 'skip':
                    line_values.append({
                        'wizard_id': self.id,
                        'sheet_name': worksheet.title,
                        'excel_row': row_number,
                        'skipped': True,
                        'error_message': False,
                        'warning_message': _(
                            'Ignored because the row was marked '
                            '"Moved to 2026 tab".'
                        ),
                    })
                    continue

                errors = []

                first_name = (
                    str(values['First Name']).strip()
                    if not self._is_empty(values['First Name'])
                    else False
                )
                last_name = (
                    str(values['Last Name']).strip()
                    if not self._is_empty(values['Last Name'])
                    else False
                )
                email = (
                    str(values['Email']).strip()
                    if not self._is_empty(values['Email'])
                    else False
                )

                if not first_name:
                    errors.append(_('First Name is required.'))

                if not last_name:
                    errors.append(_('Last Name is required.'))

                if not email:
                    errors.append(_('Email is required.'))

                if status_error:
                    errors.append(status_error)

                assessment_date = self._parse_date(
                    values['Date'],
                    workbook.epoch,
                )

                if (
                    status == 'completed'
                    and not assessment_date
                ):
                    errors.append(_(
                        'Completed assessments must have an assessment date.'
                    ))

                if (
                    not self._is_empty(values['Date'])
                    and not assessment_date
                ):
                    errors.append(_(
                        'The date value could not be interpreted.'
                    ))

                assessment_type, type_error = (
                    self._find_catalog_record(
                        'pao.qa.assessment.type',
                        values['Assessment Type'],
                    )
                )

                assessment_scope, scope_error = (
                    self._find_catalog_record(
                        'pao.qa.assessment.scope',
                        values['Assessment Scope'],
                    )
                )

                priority, priority_error = (
                    self._find_catalog_record(
                        'pao.qa.assessment.priority',
                        values['Priority'],
                    )
                )

                for catalog_error in (
                    type_error,
                    scope_error,
                    priority_error,
                ):
                    if catalog_error:
                        errors.append(catalog_error)

                
                country = self._find_country(values['Country'])

                candidates = self._find_auditor_candidates(
                    first_name,
                    last_name,
                    email,
                )

                partner = False
                warnings = []

                if len(candidates) == 1:
                    partner = candidates
                elif len(candidates) > 1:
                    warnings.append(_(
                        'Multiple auditor contacts match this row. '
                        'Select the correct contact before importing.'
                    ))

                if not country and not candidates:
                    errors.append(_(
                        'Country "%s" was not found. '
                        'Use a valid ISO country code.'
                    ) % (values['Country'] or ''))

                line_values.append({
                    'wizard_id': self.id,
                    'sheet_name': worksheet.title,
                    'tracker_year': worksheet.title,
                    'excel_row': row_number,

                    'first_name': first_name,
                    'last_name': last_name,
                    'email': email,

                    'country_id': country.id if country else False,

                    'assessment_type_id': (
                        assessment_type.id if assessment_type else False
                    ),
                    'assessment_scope_id': (
                        assessment_scope.id if assessment_scope else False
                    ),
                    'priority_id': (
                        priority.id if priority else False
                    ),

                    'state': status or 'not_scheduled',
                    'assessment_date': assessment_date,

                    'assessor': (
                        str(values['Assessor']).strip()
                        if not self._is_empty(values['Assessor'])
                        else False
                    ),
                    'notes': (
                        str(values['Notes']).strip()
                        if not self._is_empty(values['Notes'])
                        else False
                    ),
                    'ops_notes': (
                        str(values['Ops Notes']).strip()
                        if not self._is_empty(values['Ops Notes'])
                        else False
                    ),

                    'candidate_partner_ids': [
                        (6, 0, candidates.ids)
                    ],
                    'partner_id': partner.id if partner else False,

                    'error_message': '\n'.join(errors) or False,
                    'warning_message': '\n'.join(warnings) or False,
                })


        workbook.close()

        if not valid_sheets:
            raise UserError(_(
                'No sheets with the required QA Assessments structure '
                'were found in this workbook.'
            ))

        if not line_values:
            raise UserError(_(
                'The workbook contains valid sheet structures, '
                'but no data rows were found.'
            ))

        self.env['pao.qa.import.wizard.line'].create(line_values)

        self.analyzed = True

        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    # ---------------------------------------------------------
    # Import
    # ---------------------------------------------------------

    def action_import(self):
        self.ensure_one()

        if not self.analyzed:
            raise UserError(_('Analyze the Excel file first.'))

        if not self.line_ids:
            raise UserError(_('There are no rows to import.'))

        if self.company_id not in self.env.companies:
            raise UserError(
                _('You do not have access to the selected company.')
            )

        # A manually selected partner must belong to the candidates
        # found during analysis and must still be an auditor.
        for line in self.line_ids.filtered(
            lambda item: not item.skipped
        ):
            
            if len(line.candidate_partner_ids) > 1 and not line.partner_id:
                raise UserError(_(
                    'Select an auditor contact for sheet "%s", row %s.'
                ) % (line.sheet_name, line.excel_row))

            if line.candidate_partner_ids and line.partner_id:
                if line.partner_id not in line.candidate_partner_ids:
                    raise UserError(_(
                        'The selected auditor is not one of the '
                        'matching contacts for Excel row %s.'
                    ) % line.excel_row)

                if not line.partner_id.ado_is_auditor:
                    raise UserError(_(
                        'The selected contact is no longer marked '
                        'as an auditor.'
                    ))

        blocking_lines = self.line_ids.filtered(
            lambda line: not line.skipped and line.error_message
        )

        if blocking_lines:
            details = []
            for line in blocking_lines:
                details.append(
                    '%s / row %s: %s' % (
                        line.sheet_name,
                        line.excel_row,
                        line.error_message,
                    )
                )

            raise UserError(
                _('The import cannot continue. Please fix these rows:\n\n%s')
                % '\n'.join(details)
            )

        records_to_create = []

        for line in self.line_ids.filtered(
            lambda item: not item.skipped
        ):
            country = line.country_id

            if line.partner_id and line.partner_id.country_id:
                country = line.partner_id.country_id

            if not country:
                raise UserError(_(
                    'A country is required for Excel row %s.'
                ) % line.excel_row)

            records_to_create.append({
                'partner_id': line.partner_id.id or False,
                'first_name': line.first_name,
                'last_name': line.last_name,
                'email': line.email,
                'country_id': country.id,

                'assessment_type': line.assessment_type_id.id,
                'assessment_scope': line.assessment_scope_id.id,
                'priority': line.priority_id.id,

                'state': line.state,
                'assessment_date': line.assessment_date,

                'assessor': line.assessor,
                'notes': line.notes,
                'ops_notes': line.ops_notes,

                'tracker_year': line.tracker_year,
                'company_id': self.company_id.id,
                'source': 'import',
            })

        if not records_to_create:
            raise UserError(_('There are no records to import.'))

        # The context exception is intentionally limited to this
        # import operation. It does not persist on the records.
        self.env['pao.qa.assessments'].with_context(
            allow_import_without_auditor=True,
        ).create(records_to_create)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Import completed'),
                'message': _(
                    '%s assessment records were imported successfully.'
                ) % len(records_to_create),
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.act_window_close',
                },
            },
        }


class PaoQaImportWizardLine(models.TransientModel):
    _name = 'pao.qa.import.wizard.line'
    _description = 'QA Assessments Import Preview Line'
    _order = 'sheet_name, excel_row'

    wizard_id = fields.Many2one(
        'pao.qa.import.wizard',
        required=True,
        ondelete='cascade',
    )

    sheet_name = fields.Char(
        string='Sheet',
        readonly=True,
    )
    tracker_year = fields.Char(
        readonly=True,
    )
    excel_row = fields.Integer(
        string='Excel Row',
        readonly=True,
    )

    skipped = fields.Boolean(
        readonly=True,
    )

    first_name = fields.Char(
        string='First Name',
    )
    last_name = fields.Char(
        string='Last Name',
    )
    email = fields.Char()

    country_id = fields.Many2one(
        'res.country',
        string='Country',
    )

    assessment_type_id = fields.Many2one(
        'pao.qa.assessment.type',
        string='Assessment Type',
    )
    assessment_scope_id = fields.Many2one(
        'pao.qa.assessment.scope',
        string='Assessment Scope',
    )
    priority_id = fields.Many2one(
        'pao.qa.assessment.priority',
        string='Priority',
    )

    state = fields.Selection(
        selection=[
            ('not_scheduled', 'Not Scheduled'),
            ('scheduled', 'Scheduled'),
            ('pending_report', 'Pending Report'),
            ('completed', 'Completed'),
        ],
        string='Status',
    )

    assessment_date = fields.Date(
        string='Date',
    )

    assessor = fields.Char()
    notes = fields.Text()
    ops_notes = fields.Text()

    candidate_partner_ids = fields.Many2many(
        'res.partner',
        string='Matching Auditors',
    )

    partner_id = fields.Many2one(
        'res.partner',
        string='Auditor Contact',
        domain="[('id', 'in', candidate_partner_ids)]",
    )

    error_message = fields.Text(
        readonly=True,
    )
    warning_message = fields.Text(
        readonly=True,
    )
