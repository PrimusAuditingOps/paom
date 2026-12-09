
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

    available_company_ids = fields.Many2many(
        'res.company',
        compute='_compute_available_company_ids',
    )

    line_ids = fields.One2many(
        'pao.qa.import.wizard.line',
        'wizard_id',
        string='Import Preview',
    )

    analyzed = fields.Boolean(default=False)

    total_rows = fields.Integer(compute='_compute_totals')
    importable_rows = fields.Integer(compute='_compute_totals')
    skipped_rows = fields.Integer(compute='_compute_totals')
    error_rows = fields.Integer(compute='_compute_totals')

    # ---------------------------------------------------------
    # USER COMPANY ACCESS
    # ---------------------------------------------------------

    def _get_user_available_company_ids(self):
        """Return every company assigned to the current user.

        Read the user's company assignment independently from the active
        multi-company switcher. Contact searches still run as the current
        user; this method does not grant additional access.
        """
        user = self.env['res.users'].sudo().browse(self.env.uid)
        return user.company_ids.ids

    # ---------------------------------------------------------
    # COMPUTED FIELDS
    # ---------------------------------------------------------

    @api.depends_context('uid')
    def _compute_available_company_ids(self):
        company_ids = self._get_user_available_company_ids()
        for wizard in self:
            wizard.available_company_ids = [(6, 0, company_ids)]

    @api.depends(
        'line_ids',
        'line_ids.skipped',
        'line_ids.error_message',
    )
    def _compute_totals(self):
        for wizard in self:
            lines = wizard.line_ids

            wizard.total_rows = len(lines)
            wizard.skipped_rows = len(
                lines.filtered(lambda line: line.skipped)
            )
            wizard.error_rows = len(
                lines.filtered(
                    lambda line: not line.skipped and line.error_message
                )
            )
            wizard.importable_rows = len(
                lines.filtered(
                    lambda line: not line.skipped and not line.error_message
                )
            )

    # ---------------------------------------------------------
    # NORMALIZATION
    # ---------------------------------------------------------

    @api.model
    def _normalize_text(self, value):
        if value is None:
            return ''

        value = str(value).strip().casefold()

        value = unicodedata.normalize('NFKD', value)
        value = ''.join(
            char for char in value
            if not unicodedata.combining(char)
        )

        return re.sub(r'[^a-z0-9]', '', value)

    @api.model
    def _is_empty(self, value):
        if value is None or value is False:
            return True

        if isinstance(value, str):
            return not value.strip()

        return False

    @api.model
    def _has_identity_data(self, values):
        """A worksheet row is a QA record only if it has identity data.

        Status, formatting, notes, formulas returning blanks, or other
        residual cells alone must not create preview records.
        """
        return any(
            not self._is_empty(values.get(field_name))
            for field_name in ('first_name', 'last_name', 'email')
        )

    # ---------------------------------------------------------
    # EXCEL STRUCTURE
    # ---------------------------------------------------------

    @api.model
    def _find_header_row(self, worksheet):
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

        # Search the first ten rows for the header.
        for row_number in range(
            1,
            min(10, worksheet.max_row) + 1,
        ):
            headers = {
                self._normalize_text(cell.value)
                for cell in worksheet[row_number]
                if not self._is_empty(cell.value)
            }

            if required_headers.issubset(headers):
                return row_number

        return False

    @api.model
    def _get_header_map(self, worksheet, header_row):
        header_map = {}

        for column_index, cell in enumerate(
            worksheet[header_row],
            start=1,
        ):
            normalized = self._normalize_text(cell.value)

            if normalized:
                header_map[normalized] = column_index

        return header_map

    @api.model
    def _read_row_values(self, row, header_map):
        """
        Read only the columns relevant to the importer.
        The order of columns in Excel does not matter.
        """
        headers = {
            'first_name': 'firstname',
            'last_name': 'lastname',
            'email': 'email',
            'country': 'country',
            'assessment_type': 'assessmenttype',
            'assessment_scope': 'assessmentscope',
            'priority': 'priority',
            'status': 'status',
            'date': 'date',
            'assessor': 'assessor',
            'notes': 'notes',
            'ops_notes': 'opsnotes',
        }

        values = {}

        for key, normalized_header in headers.items():
            column_index = header_map.get(normalized_header)

            if column_index:
                values[key] = row[column_index - 1]
            else:
                values[key] = False

        return values

    # ---------------------------------------------------------
    # DATE PARSING
    # ---------------------------------------------------------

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
                return datetime.strptime(
                    value,
                    date_format,
                ).date()
            except ValueError:
                continue

        return False

    # ---------------------------------------------------------
    # CATALOGS
    # ---------------------------------------------------------

    @api.model
    def _find_catalog_record(self, model_name, value):
        normalized_value = self._normalize_text(value)

        if not normalized_value:
            return False

        records = self.env[model_name].search([])

        matches = records.filtered(
            lambda record:
                self._normalize_text(record.name) == normalized_value
                or self._normalize_text(record.internal_name)
                == normalized_value
        )

        if len(matches) == 1:
            return matches

        return False

    # ---------------------------------------------------------
    # COUNTRIES
    # ---------------------------------------------------------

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
    # AUDITOR MATCHING
    # ---------------------------------------------------------

    @api.model
    def _extract_email_addresses(self, value):
        """Return normalized email addresses found in a contact email value.

        This also supports contacts whose email field contains more than
        one address separated by commas, semicolons, spaces or line breaks.
        """
        if not value:
            return set()

        addresses = re.findall(
            r"[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@"
            r"[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?"
            r"(?:\.[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?)+",
            str(value),
            flags=re.IGNORECASE,
        )
        return {address.strip().casefold() for address in addresses}

    @api.model
    def _name_matches_import_row(
        self, partner_first_name, partner_name, first_name, last_name
    ):
        """Compare imported first/surname tokens against a full contact name.

        The imported Last Name may contain multiple words. All its
        normalized tokens must be present in the contact name, in order;
        extra middle names or additional surnames are allowed.
        Punctuation and case are ignored.
        """
        partner_tokens = [
            self._normalize_text(token)
            for token in re.findall(r"[^\W_]+", partner_name or '', re.UNICODE)
        ]
        partner_tokens = [token for token in partner_tokens if token]

        excel_first_tokens = [
            self._normalize_text(token)
            for token in re.findall(r"[^\W_]+", first_name or '', re.UNICODE)
        ]
        excel_last_tokens = [
            self._normalize_text(token)
            for token in re.findall(r"[^\W_]+", last_name or '', re.UNICODE)
        ]
        excel_first_tokens = [token for token in excel_first_tokens if token]
        excel_last_tokens = [token for token in excel_last_tokens if token]

        if not partner_tokens or not excel_first_tokens or not excel_last_tokens:
            return False

        # Use the assessment model's established name-splitting method
        # for the contact's first name. The complete name is retained below
        # to support compound surnames and extra name tokens.
        if self._normalize_text(partner_first_name) != excel_first_tokens[0]:
            return False

        # Match every imported surname token in order, allowing other name
        # tokens between them (e.g. two surnames or a middle name).
        position = 1
        for surname_token in excel_last_tokens:
            try:
                position = partner_tokens.index(surname_token, position) + 1
            except ValueError:
                return False

        return True

    @api.model
    def _find_auditor_candidates(self, first_name, last_name, email):
        """Find matching auditor contacts in all companies available to the user.

        The import wizard's selected company determines the company of the
        new QA assessment only. It must not prioritize or restrict auditor
        matching. The search is performed as the current user and with all
        companies assigned to that user in the allowed_company_ids context.
        """
        user_company_ids = self._get_user_available_company_ids()
        Partner = self.env['res.partner'].with_context(
            allowed_company_ids=user_company_ids,
            active_test=False,
        )

        if not email:
            return Partner.browse()

        imported_emails = self._extract_email_addresses(email)
        if not imported_emails:
            return Partner.browse()

        # Search only auditor contacts. A non-auditor with the same email
        # must never suppress a valid auditor match.
        email_domain = [('ado_is_auditor', '=', True)]
        email_list = sorted(imported_emails)
        if len(email_list) > 1:
            email_domain.extend(['|'] * (len(email_list) - 1))
        email_domain.extend(
            [('email', 'ilike', address) for address in email_list]
        )
        partners = Partner.search(email_domain)

        assessment_model = self.env['pao.qa.assessments']
        matches = Partner.browse()
        for partner in partners:
            partner_emails = self._extract_email_addresses(partner.email)
            if not imported_emails.intersection(partner_emails):
                continue

            partner_first, _partner_last = (
                assessment_model._split_partner_name(partner.name)
            )
            if self._name_matches_import_row(
                partner_first,
                partner.name,
                first_name,
                last_name,
            ):
                matches |= partner

        return matches

    # ---------------------------------------------------------
    # STATUS
    # ---------------------------------------------------------

    @api.model
    def _map_status(self, value):
        normalized = self._normalize_text(value)

        if not normalized:
            return 'not_scheduled', False, False

        if normalized == 'movedto2026tab':
            return False, False, True

        mapping = {
            'notscheduled': 'not_scheduled',
            'scheduled': 'scheduled',
            'pendingreport': 'pending_report',
            'completed': 'completed',
        }

        state = mapping.get(normalized)

        if not state:
            return 'not_scheduled', True, False

        return state, False, False

    # ---------------------------------------------------------
    # ANALYZE
    # ---------------------------------------------------------

    def action_analyze(self):
        self.ensure_one()

        # Odoo's active allowed_company_ids context can contain only the
        # companies currently enabled in the multi-company switcher. For this
        # wizard, use every company assigned to the user. This does not grant
        # additional access: it only restores the user's full company access.
        user_company_ids = self._get_user_available_company_ids()
        analysis_context = dict(
            self.env.context,
            allowed_company_ids=user_company_ids,
        )
        self = self.with_context(analysis_context)

        if not self.file:
            raise UserError(_('Please upload an Excel file.'))

        if not self.company_id:
            raise UserError(_('Please select a company.'))

        if self.company_id.id not in user_company_ids:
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

            # Ignore sheets without the required structure.
            if not header_row:
                continue

            valid_sheets += 1

            header_map = self._get_header_map(
                worksheet,
                header_row,
            )

            # Iterate through rows but create preview records only
            # when at least one relevant cell contains actual data.
            for row_number, row in enumerate(
                worksheet.iter_rows(
                    min_row=header_row + 1,
                    values_only=True,
                ),
                start=header_row + 1,
            ):
                values = self._read_row_values(
                    row,
                    header_map,
                )

                # Ignore rows without auditor identity data. This is
                # intentionally stricter than checking every mapped cell:
                # residual status/notes/formula values must not create
                # thousands of false Not Scheduled records.
                if not self._has_identity_data(values):
                    continue

                first_name = (
                    str(values['first_name']).strip()
                    if not self._is_empty(values['first_name'])
                    else False
                )

                last_name = (
                    str(values['last_name']).strip()
                    if not self._is_empty(values['last_name'])
                    else False
                )

                email = (
                    str(values['email']).strip()
                    if not self._is_empty(values['email'])
                    else False
                )

                state, status_error, skipped = self._map_status(
                    values['status']
                )

                # Ignore moved records completely.
                if skipped:
                    line_values.append({
                        'wizard_id': self.id,
                        'sheet_name': worksheet.title,
                        'excel_row': row_number,
                        'tracker_year': worksheet.title,
                        'skipped': True,
                    })
                    continue

                assessment_date = self._parse_date(
                    values['date'],
                    workbook.epoch,
                )

                date_parse_error = (
                    not self._is_empty(values['date'])
                    and not assessment_date
                )

                country = self._find_country(
                    values['country']
                )

                assessment_type = self._find_catalog_record(
                    'pao.qa.assessment.type',
                    values['assessment_type'],
                )

                assessment_scope = self._find_catalog_record(
                    'pao.qa.assessment.scope',
                    values['assessment_scope'],
                )

                priority = self._find_catalog_record(
                    'pao.qa.assessment.priority',
                    values['priority'],
                )

                candidates = self._find_auditor_candidates(
                    first_name,
                    last_name,
                    email,
                )

                # Automatically assign only when exactly one auditor match
                # exists across all companies available to this user.
                # Multiple matches always require an explicit user choice,
                # regardless of the import wizard's selected company.
                partner = candidates if len(candidates) == 1 else False

                line_values.append({
                    'wizard_id': self.id,

                    'sheet_name': worksheet.title,
                    'excel_row': row_number,
                    'tracker_year': worksheet.title,

                    'first_name': first_name,
                    'last_name': last_name,
                    'email': email,

                    'source_country': (
                        str(values['country']).strip()
                        if not self._is_empty(values['country'])
                        else False
                    ),
                    'country_id': country.id if country else False,

                    'source_assessment_type': (
                        str(values['assessment_type']).strip()
                        if not self._is_empty(values['assessment_type'])
                        else False
                    ),
                    'assessment_type_id': (
                        assessment_type.id if assessment_type else False
                    ),

                    'source_assessment_scope': (
                        str(values['assessment_scope']).strip()
                        if not self._is_empty(values['assessment_scope'])
                        else False
                    ),
                    'assessment_scope_id': (
                        assessment_scope.id if assessment_scope else False
                    ),

                    'source_priority': (
                        str(values['priority']).strip()
                        if not self._is_empty(values['priority'])
                        else False
                    ),
                    'priority_id': (
                        priority.id if priority else False
                    ),

                    'source_status': (
                        str(values['status']).strip()
                        if not self._is_empty(values['status'])
                        else False
                    ),
                    'state': state,
                    'status_error': status_error,

                    'source_date': (
                        str(values['date'])
                        if not self._is_empty(values['date'])
                        else False
                    ),
                    'assessment_date': assessment_date,
                    'date_parse_error': date_parse_error,

                    'assessor': (
                        str(values['assessor']).strip()
                        if not self._is_empty(values['assessor'])
                        else False
                    ),
                    'notes': (
                        str(values['notes']).strip()
                        if not self._is_empty(values['notes'])
                        else False
                    ),
                    'ops_notes': (
                        str(values['ops_notes']).strip()
                        if not self._is_empty(values['ops_notes'])
                        else False
                    ),

                    'candidate_partner_ids': [
                        (6, 0, candidates.ids)
                    ],
                    'partner_id': partner.id if partner else False,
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

        # Create preview lines under the same full-company context used
        # for matching. Their computed fields read partner_id and
        # candidate_partner_ids, so they must not fall back to the
        # originally active (possibly single-company) session context.
        ImportLine = self.env['pao.qa.import.wizard.line'].with_context(
            allowed_company_ids=user_company_ids,
        )
        ImportLine.create(line_values)

        self.analyzed = True

        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            # Keep the full set of companies available while the preview
            # and its related auditor contacts are displayed in the client.
            'context': dict(
                self.env.context,
                allowed_company_ids=user_company_ids,
            ),
        }

    # ---------------------------------------------------------
    # IMPORT
    # ---------------------------------------------------------

    def action_import(self):
        self.ensure_one()

        # The preview may contain auditor contacts from any company the
        # current user is authorized for, even if those companies are not
        # active in the session's multi-company switcher.
        user_company_ids = self._get_user_available_company_ids()
        import_context = dict(
            self.env.context,
            allowed_company_ids=user_company_ids,
        )
        self = self.with_context(import_context)

        if not self.analyzed:
            raise UserError(_('Analyze the Excel file first.'))

        if not self.line_ids:
            raise UserError(_('There are no rows to import.'))

        if self.company_id.id not in user_company_ids:
            raise UserError(
                _('You do not have access to the selected company.')
            )

        active_lines = self.line_ids.filtered(
            lambda line: not line.skipped
        )

        # Revalidate all rows before importing.
        active_lines.invalidate_recordset()

        invalid_lines = active_lines.filtered(
            lambda line: line.error_message
        )

        if invalid_lines:
            details = []

            for line in invalid_lines:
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

        for line in active_lines:
            if line.partner_id and not line.partner_id.ado_is_auditor:
                raise UserError(_(
                    'The selected contact in sheet "%s", row %s '
                    'is no longer marked as an auditor.'
                ) % (line.sheet_name, line.excel_row))

            country = line.country_id

            if line.partner_id and line.partner_id.country_id:
                country = line.partner_id.country_id

            if not country:
                raise UserError(_(
                    'A country is required for sheet "%s", row %s.'
                ) % (line.sheet_name, line.excel_row))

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

                'tracker_year': line.tracker_year,

                'assessor': line.assessor,
                'notes': line.notes,
                'ops_notes': line.ops_notes,

                'company_id': self.company_id.id,
                'source': 'import',
            })

        if not records_to_create:
            raise UserError(_('There are no records to import.'))

        Assessment = self.env['pao.qa.assessments'].with_company(
            self.company_id
        ).with_context(
            allow_import_without_auditor=True,
        )

        Assessment.create(records_to_create)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Import completed'),
                'message': _(
                    '%s assessment records were imported successfully. '
                    '%s rows were ignored.'
                ) % (
                    len(records_to_create),
                    self.skipped_rows,
                ),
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
    excel_row = fields.Integer(
        string='Excel Row',
        readonly=True,
    )

    tracker_year = fields.Char(
        readonly=True,
    )

    skipped = fields.Boolean(
        readonly=True,
    )

    # ---------------------------------------------------------
    # Assessment data
    # ---------------------------------------------------------

    first_name = fields.Char(string='First Name')
    last_name = fields.Char(string='Last Name')
    email = fields.Char(string='Email')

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
        default='not_scheduled',
    )

    assessment_date = fields.Date(string='Date')

    partner_id = fields.Many2one(
        'res.partner',
        string='Auditor Contact',
        domain="[('ado_is_auditor', '=', True)]",
    )

    candidate_partner_ids = fields.Many2many(
        'res.partner',
        string='Matching Auditors',
    )

    # ---------------------------------------------------------
    # Source values (used for validation and correction)
    # ---------------------------------------------------------

    source_country = fields.Char()
    source_assessment_type = fields.Char()
    source_assessment_scope = fields.Char()
    source_priority = fields.Char()
    source_status = fields.Char()
    source_date = fields.Char()

    status_error = fields.Boolean(default=False)
    date_parse_error = fields.Boolean(default=False)

    # ---------------------------------------------------------
    # Preserved assessment fields
    # ---------------------------------------------------------

    assessor = fields.Char()
    notes = fields.Text()
    ops_notes = fields.Text()

    # ---------------------------------------------------------
    # Dynamic validation
    # ---------------------------------------------------------

    error_message = fields.Text(
        compute='_compute_validation',
    )

    warning_message = fields.Text(
        compute='_compute_validation',
    )

    @api.depends(
        'skipped',
        'first_name',
        'last_name',
        'email',
        'country_id',
        'partner_id',
        'partner_id.country_id',
        'partner_id.ado_is_auditor',
        'assessment_type_id',
        'assessment_scope_id',
        'priority_id',
        'state',
        'assessment_date',
        'status_error',
        'date_parse_error',
        'candidate_partner_ids',
    )
    def _compute_validation(self):
        for line in self:
            errors = []
            warnings = []

            if line.skipped:
                line.error_message = False
                line.warning_message = _(
                    'Ignored: row marked "Moved to 2026 tab".'
                )
                continue

            if not (line.first_name or '').strip():
                errors.append(_('First Name is required.'))

            if not (line.last_name or '').strip():
                errors.append(_('Last Name is required.'))

            if not (line.email or '').strip():
                errors.append(_('Email is required.'))

            if line.partner_id and not line.partner_id.ado_is_auditor:
                errors.append(_(
                    'The selected contact is not marked as an auditor.'
                ))

            if not (
                line.country_id
                or (line.partner_id and line.partner_id.country_id)
            ):
                errors.append(_(
                    'Country is required. Select a country or an auditor '
                    'contact that has a country assigned.'
                ))

            if not line.assessment_type_id:
                errors.append(_(
                    'Assessment Type must be selected from the catalog.'
                ))

            if not line.assessment_scope_id:
                errors.append(_(
                    'Assessment Scope must be selected from the catalog.'
                ))

            if not line.priority_id:
                errors.append(_(
                    'Priority must be selected from the catalog.'
                ))

            if line.status_error:
                errors.append(_(
                    'The original Status value "%s" is not recognized. '
                    'Select a valid status.'
                ) % (line.source_status or ''))

            if line.date_parse_error:
                errors.append(_(
                    'The original Date value "%s" could not be interpreted. '
                    'Enter a valid date.'
                ) % (line.source_date or ''))

            if (
                line.state == 'completed'
                and not line.assessment_date
            ):
                errors.append(_(
                    'Completed assessments must have an assessment date.'
                ))

            if (
                len(line.candidate_partner_ids) > 1
                and not line.partner_id
            ):
                errors.append(_(
                    'Multiple auditor contacts match this row. '
                    'Select the correct contact.'
                ))

            if (
                not line.partner_id
                and not line.candidate_partner_ids
            ):
                warnings.append(_(
                    'No matching auditor contact was found. '
                    'The assessment can be imported without a contact.'
                ))

            line.error_message = '\n'.join(errors) or False
            line.warning_message = '\n'.join(warnings) or False

    # ---------------------------------------------------------
    # Onchanges
    # ---------------------------------------------------------

    @api.onchange('assessment_date')
    def _onchange_assessment_date(self):
        for line in self:
            if line.assessment_date:
                line.date_parse_error = False

    @api.onchange('state')
    def _onchange_state(self):
        for line in self:
            if line.state:
                line.status_error = False
