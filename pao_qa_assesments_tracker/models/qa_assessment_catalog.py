import re

from odoo import api, fields, models, _


class PaoQaAssessmentCatalogMixin(models.AbstractModel):
    _name = 'pao.qa.assessment.catalog.mixin'
    _description = 'QA Assessment Catalog Mixin'

    name = fields.Char(
        string='Name',
        required=True,
    )

    internal_name = fields.Char(
        string='Internal Name',
        compute='_compute_internal_name',
        store=True,
        readonly=True,
    )
    
    active = fields.Boolean(string="Active", default=True)

    @api.depends('name')
    def _compute_internal_name(self):
        for rec in self:
            rec.internal_name = re.sub(
                r'\s+',
                '_',
                (rec.name or '').strip().lower(),
            )


class PaoQaAssessmentType(models.Model):
    _name = 'pao.qa.assessment.type'
    _description = 'QA Assessment Type'
    _inherit = 'pao.qa.assessment.catalog.mixin'
    _order = 'name'

    _sql_constraints = [
        (
            'internal_name_unique',
            'UNIQUE(internal_name)',
            'The internal name must be unique.',
        ),
    ]


class PaoQaAssessmentScope(models.Model):
    _name = 'pao.qa.assessment.scope'
    _description = 'QA Assessment Scope'
    _inherit = 'pao.qa.assessment.catalog.mixin'
    _order = 'name'

    _sql_constraints = [
        (
            'internal_name_unique',
            'UNIQUE(internal_name)',
            'The internal name must be unique.',
        ),
    ]


class PaoQaAssessmentPriority(models.Model):
    _name = 'pao.qa.assessment.priority'
    _description = 'QA Assessment Priority'
    _inherit = 'pao.qa.assessment.catalog.mixin'
    _order = 'name'

    _sql_constraints = [
        (
            'internal_name_unique',
            'UNIQUE(internal_name)',
            'The internal name must be unique.',
        ),
    ]
    
class PaoQaAssessmentScheme(models.Model):
    _name = 'pao.qa.assessment.scheme'
    _description = 'QA Assessment scheme'
    _inherit = 'pao.qa.assessment.catalog.mixin'
    _order = 'name'

    _sql_constraints = [
        (
            'internal_name_unique',
            'UNIQUE(internal_name)',
            'The internal name must be unique.',
        ),
    ]