# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare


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
        domain=[('detailed_type', '=', 'product')])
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
    stock_move_id = fields.Many2one(
        'stock.move', string='Salida de inventario', readonly=True, copy=False)
    return_move_id = fields.Many2one(
        'stock.move', string='Devolución de inventario', readonly=True, copy=False)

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
        if any(b.sudo().stock_move_id or b.sudo().return_move_id for b in benefits):
            raise UserError(_('Los movimientos de inventario los genera el sistema.'))
        return benefits

    def write(self, vals):
        if 'stock_move_id' in vals or 'return_move_id' in vals:
            raise UserError(_('Los movimientos de inventario los genera el sistema.'))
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
        # El movimiento se crea con sudo: validar antes el permiso del usuario.
        self.check_access_rights('write')
        self.check_access_rule('write')
        for benefit in self:
            if benefit.state != 'draft':
                raise UserError(_('Solo se pueden entregar beneficios en borrador.'))
            vals = {'state': 'delivered'}
            if benefit.use_product:
                # El costo queda fijo al momento de la entrega.
                benefit.price_unit = benefit._get_product_cost()
                vals['stock_move_id'] = benefit._deliver_stock().id
            super(PaoRetentionBenefit, benefit).write(vals)
        return True

    def action_cancel(self):
        if not self.env.user.has_group('sales_team.group_sale_manager'):
            raise AccessError(_('Solo el administrador de Ventas puede cancelar beneficios.'))
        self.check_access_rights('write')
        self.check_access_rule('write')
        for benefit in self:
            if benefit.state != 'delivered':
                raise UserError(_('Solo se pueden cancelar beneficios entregados.'))
            vals = {'state': 'cancel'}
            move = benefit.sudo().stock_move_id
            if move:
                vals['return_move_id'] = benefit._do_stock_move(
                    move.location_dest_id, move.location_id, origin_move=move).id
            super(PaoRetentionBenefit, benefit).write(vals)
        return True

    def _deliver_stock(self):
        """Descuenta el producto de la ubicación del responsable."""
        self.ensure_one()
        product = self.product_id
        if product.detailed_type != 'product':
            raise UserError(_(
                'El producto "%s" debe ser almacenable para controlar su inventario.',
                product.display_name))
        source = self.env['stock.location'].sudo().search([
            ('retention_user_id', '=', self.user_id.id),
            ('company_id', '=', self.company_id.id),
            ('usage', '=', 'internal'),
        ], limit=1)
        if not source:
            raise UserError(_(
                '%s no tiene una ubicación de inventario asignada.', self.user_id.name))
        available = self.env['stock.quant'].sudo()._get_available_quantity(
            product, source, strict=True)
        if float_compare(available, self.quantity,
                         precision_rounding=product.uom_id.rounding) < 0:
            raise UserError(_(
                '%(user)s solo tiene %(available)s de "%(product)s".',
                user=self.user_id.name, available=available,
                product=product.display_name))
        destination = self.partner_id.with_company(self.company_id).property_stock_customer
        return self._do_stock_move(source, destination)

    def _do_stock_move(self, source, destination, origin_move=None):
        self.ensure_one()
        reference = _('Retención: %s', self.partner_id.display_name)
        move = self.env['stock.move'].sudo().with_company(self.company_id).create({
            'name': reference,
            'origin': reference,
            'product_id': self.product_id.id,
            'product_uom': self.product_id.uom_id.id,
            'product_uom_qty': self.quantity,
            'location_id': source.id,
            'location_dest_id': destination.id,
            'partner_id': self.partner_id.id,
            'company_id': self.company_id.id,
            'origin_returned_move_id': origin_move.id if origin_move else False,
        })
        move._action_confirm(merge=False)
        move._action_assign()
        move.quantity = self.quantity
        move.picked = True
        move._action_done()
        if move.state != 'done':
            raise UserError(_('No se pudo completar el movimiento de inventario.'))
        return move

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
