"""Preserve existing Expense Report -> Purchase Order links."""


def migrate(cr, version):
    cr.execute("""
        CREATE TABLE IF NOT EXISTS hr_expense_sheet_purchase_order_rel (
            expense_sheet_id INTEGER NOT NULL,
            purchase_order_id INTEGER NOT NULL,
            PRIMARY KEY (expense_sheet_id, purchase_order_id)
        )
    """)

    # The old Many2one column is intentionally read before the ORM updates
    # the model definition. Existing links are copied into the new M2M table.
    cr.execute("""
        SELECT column_name
          FROM information_schema.columns
         WHERE table_name = 'hr_expense_sheet'
           AND column_name = 'purchase_order'
    """)
    if cr.fetchone():
        cr.execute("""
            INSERT INTO hr_expense_sheet_purchase_order_rel
                (expense_sheet_id, purchase_order_id)
            SELECT id, purchase_order
              FROM hr_expense_sheet
             WHERE purchase_order IS NOT NULL
            ON CONFLICT (expense_sheet_id, purchase_order_id) DO NOTHING
        """)
