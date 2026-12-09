import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Copy the old Many2one (purchase_order) into the new Many2many."""
    cr.execute("""
        INSERT INTO hr_expense_sheet_purchase_order_rel (sheet_id, purchase_order_id)
        SELECT id, purchase_order
          FROM hr_expense_sheet
         WHERE purchase_order IS NOT NULL
            ON CONFLICT DO NOTHING
    """)
    _logger.info("Linked %s expense reports to their purchase order.", cr.rowcount)
