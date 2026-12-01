# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestRetentionBenefit(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.seller = new_test_user(
            cls.env, login='pao_ret_seller',
            groups='base.group_user,sales_team.group_sale_salesman_all_leads')
        cls.manager = new_test_user(
            cls.env, login='pao_ret_manager',
            groups='base.group_user,sales_team.group_sale_manager')
        cls.own_only = new_test_user(
            cls.env, login='pao_ret_own',
            groups='base.group_user,sales_team.group_sale_salesman')
        cls.customer = cls.env['res.partner'].create(
            {'name': 'Cliente de prueba', 'is_company': True})
        cls.course = cls.env.ref('pao_customer_retention.benefit_type_course')
        cls.souvenir = cls.env.ref('pao_customer_retention.benefit_type_souvenir')

    def _create_course(self):
        return self.env['pao.retention.benefit'].with_user(self.seller).create({
            'partner_id': self.customer.id,
            'type_id': self.course.id,
            'name': 'Curso de prueba',
            'quantity': 3,
            'price_unit': 1500,
        })

    def _create_seller_location(self):
        warehouse = self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1)
        return self.env['stock.location'].create({
            'name': 'Vendedor de prueba',
            'usage': 'internal',
            'location_id': warehouse.lot_stock_id.id,
            'retention_user_id': self.seller.id,
        })

    def _add_stock(self, product, location, quantity):
        self.env['stock.quant']._update_available_quantity(product, location, quantity)

    def _available(self, product, location):
        return self.env['stock.quant']._get_available_quantity(product, location, strict=True)

    def _create_souvenir(self, quantity):
        product = self.env['product.product'].create(
            {'name': 'Libreta de prueba', 'detailed_type': 'product', 'standard_price': 10})
        benefit = self.env['pao.retention.benefit'].with_user(self.seller).create({
            'partner_id': self.customer.id,
            'type_id': self.souvenir.id,
            'product_id': product.id,
            'quantity': quantity,
        })
        return product, benefit

    def test_delivery_and_cancel_move_stock(self):
        location = self._create_seller_location()
        product, benefit = self._create_souvenir(3)
        self._add_stock(product, location, 5)
        benefit.action_deliver()
        self.assertEqual(self._available(product, location), 2)
        self.assertEqual(benefit.sudo().stock_move_id.state, 'done')
        benefit.with_user(self.manager).action_cancel()
        self.assertEqual(self._available(product, location), 5)
        self.assertEqual(benefit.sudo().return_move_id.state, 'done')

    def test_delivery_requires_location_and_stock(self):
        product, benefit = self._create_souvenir(3)
        with self.assertRaises(UserError):
            benefit.action_deliver()
        location = self._create_seller_location()
        self._add_stock(product, location, 2)
        with self.assertRaises(UserError):
            benefit.action_deliver()
        self.assertEqual(benefit.state, 'draft')
        self.assertEqual(self._available(product, location), 2)

    def test_seller_sees_only_own_stock(self):
        location = self._create_seller_location()
        product, _benefit = self._create_souvenir(1)
        self._add_stock(product, location, 4)
        domain = [('product_id', '=', product.id)]
        Stock = self.env['pao.retention.stock']
        self.assertEqual(Stock.with_user(self.seller).search(domain).quantity, 4)
        self.assertEqual(Stock.with_user(self.manager).search(domain).quantity, 4)
        other = new_test_user(
            self.env, login='pao_ret_other',
            groups='base.group_user,sales_team.group_sale_salesman_all_leads')
        self.assertFalse(Stock.with_user(other).search(domain))

    def test_only_delivered_counts_in_total(self):
        benefit = self._create_course()
        self.assertEqual(benefit.amount_total, 4500)
        customer = self.customer.with_user(self.seller)
        self.assertEqual(customer.retention_amount_total, 0)
        benefit.action_deliver()
        customer.invalidate_recordset()
        self.assertEqual(customer.retention_amount_total, 4500)

    def test_delivered_is_locked_and_only_manager_cancels(self):
        benefit = self._create_course()
        with self.assertRaises(UserError):
            benefit.write({'state': 'delivered'})
        benefit.action_deliver()
        with self.assertRaises(UserError):
            benefit.write({'quantity': 1})
        with self.assertRaises(UserError):
            benefit.unlink()
        with self.assertRaises(AccessError):
            benefit.action_cancel()
        benefit.with_user(self.manager).action_cancel()
        self.assertEqual(benefit.state, 'cancel')

    def test_product_cost_is_frozen_on_delivery(self):
        product = self.env['product.product'].create(
            {'name': 'Pluma de prueba', 'detailed_type': 'product', 'standard_price': 12})
        location = self._create_seller_location()
        self._add_stock(product, location, 5)
        benefit = self.env['pao.retention.benefit'].with_user(self.seller).create({
            'partner_id': self.customer.id,
            'type_id': self.souvenir.id,
            'product_id': product.id,
            'quantity': 2,
        })
        self.assertEqual(benefit.price_unit, 12)
        product.standard_price = 15
        benefit.action_deliver()
        product.standard_price = 20
        self.assertEqual(benefit.price_unit, 15)
        self.assertEqual(benefit.amount_total, 30)

    def test_only_companies(self):
        person = self.env['res.partner'].create({'name': 'Persona de prueba'})
        with self.assertRaises(ValidationError):
            self.env['pao.retention.benefit'].create({
                'partner_id': person.id,
                'type_id': self.course.id,
                'name': 'Curso de prueba',
            })

    def test_own_documents_salesperson_has_no_access(self):
        with self.assertRaises(AccessError):
            self.env['pao.retention.benefit'].with_user(self.own_only).search([])

    def test_visit_creates_and_maintains_event(self):
        visit = self.env.ref('pao_customer_retention.benefit_type_visit')
        benefit = self.env['pao.retention.benefit'].with_user(self.seller).create({
            'partner_id': self.customer.id,
            'type_id': visit.id,
            'name': 'Visita de prueba',
            'date': '2027-01-15',
            'price_unit': 800,
        })
        event = benefit.sudo().calendar_event_id
        self.assertEqual(str(event.start_date), '2027-01-15')
        self.assertEqual(event.partner_ids, self.seller.partner_id)
        benefit.write({'date': '2027-01-20'})
        self.assertEqual(str(event.start_date), '2027-01-20')
        with self.assertRaises(UserError):
            benefit.write({'calendar_event_id': False})
        benefit.action_deliver()
        benefit.with_user(self.manager).action_cancel()
        self.assertFalse(event.active)

    def test_deleting_draft_visit_removes_event(self):
        visit = self.env.ref('pao_customer_retention.benefit_type_visit')
        benefit = self.env['pao.retention.benefit'].with_user(self.seller).create({
            'partner_id': self.customer.id,
            'type_id': visit.id,
            'name': 'Visita de prueba',
        })
        event = benefit.sudo().calendar_event_id
        benefit.unlink()
        self.assertFalse(event.exists())

    def test_mass_assignment_creates_drafts(self):
        other = self.env['res.partner'].create(
            {'name': 'Segundo cliente de prueba', 'is_company': True})
        wizard = self.env['pao.retention.mass.wizard'].with_user(self.seller).create({
            'partner_ids': [(6, 0, (self.customer | other).ids)],
            'type_id': self.course.id,
            'name': 'Curso masivo',
            'quantity': 2,
            'price_unit': 100,
        })
        action = wizard.action_create_benefits()
        benefits = self.env['pao.retention.benefit'].search(action['domain'])
        self.assertEqual(benefits.partner_id, self.customer | other)
        self.assertEqual(set(benefits.mapped('state')), {'draft'})
        self.assertEqual(sum(benefits.mapped('amount_total')), 400)
