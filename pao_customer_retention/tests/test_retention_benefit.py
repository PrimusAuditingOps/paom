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
            {'name': 'Pluma de prueba', 'detailed_type': 'consu', 'standard_price': 12})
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
