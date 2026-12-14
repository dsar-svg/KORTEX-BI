"""Orden real de anulación de NC y montos de comisión sin límite de precisión."""

from alembic import op
import sqlalchemy as sa


revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('returns', sa.Column('cancel_order', sa.Numeric(precision=20, scale=1), nullable=True))
    for table in ('sales_document_lines', 'return_lines'):
        for column in ('commission_net', 'commission_profit', 'commission_amount'):
            op.alter_column(table, column, type_=sa.Numeric(), existing_type=sa.Numeric(20, 4))

    # Solo evidencia propia de la entrega; una salida de origen no prueba que el borrador fue confirmado.
    op.execute("UPDATE sales_documents SET confirmed_at = NULL WHERE status = 'cancelled'")
    op.execute("""
        UPDATE sales_documents AS doc SET confirmed_at = COALESCE(
            (SELECT MIN(move.created_at) FROM stock_moves AS move
             WHERE move.document_id = doc.id AND move.kind = 'dispatch'),
            (SELECT MIN(payment.created_at) FROM payments AS payment WHERE payment.source_document_id = doc.id),
            (SELECT MIN(item.created_at) FROM returns AS item WHERE item.invoice_id = doc.id))
        WHERE doc.status = 'cancelled'
    """)
    op.execute("""
        UPDATE sales_documents AS doc SET confirmed_at = COALESCE(confirmed_at, doc.created_at)
        WHERE EXISTS (SELECT 1 FROM sales_document_lines AS line
                      WHERE line.document_id = doc.id AND line.commission_has_plan IS NOT NULL)
    """)
    op.execute("""
        WITH evidence AS (
            SELECT document_id, note, MAX(created_at) AS occurred_at FROM stock_moves
            WHERE kind = 'return' AND note LIKE 'Anulación NC-%' GROUP BY document_id, note
        )
        UPDATE returns AS item SET cancelled_at = evidence.occurred_at,
            cancellation_date = CAST(evidence.occurred_at AT TIME ZONE 'America/Caracas' AS DATE)
        FROM evidence WHERE item.invoice_id = evidence.document_id
            AND evidence.note = 'Anulación NC-' || CASE WHEN item.number <= 99999 THEN LPAD(item.number::text, 5, '0') ELSE item.number::text END
            AND item.status = 'cancelled'
    """)
    op.execute("""
        UPDATE returns AS item SET cancel_order = COALESCE(
            (SELECT MAX(other.number) FROM returns AS other
             WHERE other.invoice_id = item.invoice_id AND other.created_at <= item.cancelled_at), item.number) + 0.5
        WHERE item.status = 'cancelled' AND item.cancelled_at IS NOT NULL
    """)


def downgrade():
    op.drop_column('returns', 'cancel_order')
