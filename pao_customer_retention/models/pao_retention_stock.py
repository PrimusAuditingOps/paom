# -*- coding: utf-8 -*-
from odoo import fields, models, tools


class PaoRetentionStock(models.Model):
    """Existencias por vendedor, de solo lectura y sin permisos de Inventario."""
    _name = 'pao.retention.stock'
    _description = 'Inventario por vendedor'
    _auto = False
    _order = 'user_id, product_id'
    _depends = {
        'stock.quant': ['product_id', 'location_id', 'quantity'],
        'stock.location': ['retention_user_id', 'company_id', 'usage'],
    }

    user_id = fields.Many2one('res.users', string='Vendedor', readonly=True)
    product_id = fields.Many2one('product.product', string='Producto', readonly=True)
    company_id = fields.Many2one('res.company', string='Compañía', readonly=True)
    quantity = fields.Float(string='Existencia', readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE VIEW pao_retention_stock AS (
                SELECT MIN(q.id) AS id,
                       l.retention_user_id AS user_id,
                       q.product_id AS product_id,
                       l.company_id AS company_id,
                       SUM(q.quantity) AS quantity
                  FROM stock_quant q
                  JOIN stock_location l ON l.id = q.location_id
                 WHERE l.retention_user_id IS NOT NULL
                   AND l.usage = 'internal'
                 GROUP BY l.retention_user_id, q.product_id, l.company_id
                HAVING SUM(q.quantity) != 0
            )
        """)
