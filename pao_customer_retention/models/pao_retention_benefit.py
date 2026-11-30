# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class PaoRetentionBenefit(models.Model):
    _name = 'pao.retention.benefit'
    _description = 'Beneficio otorgado a un cliente'
    _order = 'date desc, id desc'

    partner_id = fields.Many2one(
        'res.partner', string='Cliente', required=True, index=True,
        ondelete='restrict', domain=[('is_company', '=', True)])
    type_id = fields.Many2one(
        'pao.retention.benefit.type', string='Tipo', required=True,
        index=True, ondelete='restrict')
    use_product = fields.Boolean(related='type_id.use_product')
    quantity_help = fields.Char(related='type_id.quantity_help')
    product_id = fields.Many2one(
        'product.product', string='Producto', ondelete='restrict',
        domain=[('detailed_type', 'in', ('product', 'consu'))])
    name = fields.Char(
        string='Nombre', required=True,
        compute='_compute_name', store=True, readonly=False, precompute=True)
    date = fields.Date(
        string='Fecha', required=True, index=True,
        default=fields.Date.context_today)
    quantity = fields.Float(string='Cantidad', required=True, default=1.0)
    company_id = fields.Many2one(
        'res.company', string='Compañía', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True)
    price_unit = fields.Monetary(
        string='Precio unitario',
        compute='_compute_price_unit', store=True, readonly=False, precompute=True)
    amount_total = fields.Monetary(
        string='Total invertido', compute='_compute_amount_total', store=True)
    user_id = fields.Many2one(
        'res.users', string='Responsable', required=True, index=True,
        default=lambda self: self.env.user,
        domain=[('share', '=', False)])
    contact_id = fields.Many2one(
        'res.partner', string='Recibido por',
        domain="[('id', 'child_of', partner_id), ('is_company', '=', False)]")
    sale_order_id = fields.Many2one(
        'sale.order', string='Cotización relacionada',
        domain="[('partner_id', 'child_of', partner_id)]")
    note = fields.Text(string='Observaciones')
    state = fields.Selection(
        [('draft', 'Borrador'), ('delivered', 'Entregado'), ('cancel', 'Cancelado')],
        string='Estado', required=True, default='draft', copy=False,
        index=True, readonly=True)

    @api.depends('product_id')
    def _compute_name(self):
        for benefit in self:
            if benefit.product_id:
                benefit.name = benefit.product_id.display_name
            else:
                benefit.name = benefit.name

    @api.depends('type_id', 'product_id', 'company_id')
    def _compute_price_unit(self):
        for benefit in self:
            if benefit.type_id.use_product and benefit.product_id:
                benefit.price_unit = benefit._get_product_cost()
            else:
                benefit.price_unit = benefit.price_unit

    @api.depends('quantity', 'price_unit')
    def _compute_amount_total(self):
        for benefit in self:
            benefit.amount_total = benefit.quantity * benefit.price_unit

    @api.onchange('type_id')
    def _onchange_type_id(self):
        if not self.type_id.use_product:
            self.product_id = False

    def _get_product_cost(self):
        self.ensure_one()
        return self.product_id.with_company(self.company_id).standard_price

    @api.constrains('partner_id')
    def _check_partner_is_company(self):
        for benefit in self:
            if not benefit.partner_id.is_company:
                raise ValidationError(_('El programa de retención solo aplica a empresas.'))

    @api.constrains('type_id', 'product_id')
    def _check_product(self):
        for benefit in self:
            if benefit.type_id.use_product and not benefit.product_id:
                raise ValidationError(
                    _('Selecciona el producto para el tipo "%s".', benefit.type_id.name))

    @api.constrains('quantity', 'price_unit')
    def _check_amounts(self):
        for benefit in self:
            if benefit.quantity <= 0:
                raise ValidationError(_('La cantidad debe ser mayor que cero.'))
            if benefit.price_unit < 0:
                raise ValidationError(_('El precio unitario no puede ser negativo.'))

    # Los estados solo cambian con las acciones, que llaman a super().write().
    @api.model_create_multi
    def create(self, vals_list):
        benefits = super().create(vals_list)
        if any(benefit.state != 'draft' for benefit in benefits):
            raise UserError(_('Un beneficio nuevo siempre inicia en borrador.'))
        return benefits

    def write(self, vals):
        if 'state' in vals:
            raise UserError(_('Usa los botones Entregar o Cancelar para cambiar el estado.'))
        if any(benefit.state != 'draft' for benefit in self):
            raise UserError(_('Solo se pueden editar beneficios en borrador.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if any(benefit.state != 'draft' for benefit in self):
            raise UserError(_('Solo se pueden borrar beneficios en borrador.'))

    def action_deliver(self):
        for benefit in self:
            if benefit.state != 'draft':
                raise UserError(_('Solo se pueden entregar beneficios en borrador.'))
            # El costo queda fijo al momento de la entrega.
            if benefit.use_product:
                benefit.price_unit = benefit._get_product_cost()
            super(PaoRetentionBenefit, benefit).write({'state': 'delivered'})
        return True

    def action_cancel(self):
        if not self.env.user.has_group('sales_team.group_sale_manager'):
            raise AccessError(_('Solo el administrador de Ventas puede cancelar beneficios.'))
        if any(benefit.state != 'delivered' for benefit in self):
            raise UserError(_('Solo se pueden cancelar beneficios entregados.'))
        return super().write({'state': 'cancel'})

    def action_open_dialog(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Beneficio'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(self.env.ref('pao_customer_retention.pao_retention_benefit_view_form_dialog').id, 'form')],
            'target': 'new',
        }
