"""Trazabilidad de confirmación/anulación y tabulador efectivamente aplicado."""

from alembic import op
import sqlalchemy as sa


revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('sales_documents', sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('sales_documents', sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('returns', sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('sales_document_lines', sa.Column('commission_plan_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_sales_document_lines_commission_plan_id_commission_plans'),
                          'sales_document_lines', 'commission_plans', ['commission_plan_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_sales_document_lines_commission_plan_id'), 'sales_document_lines', ['commission_plan_id'])
    op.alter_column('sales_document_lines', 'commission_margin_pct', type_=sa.Numeric(), existing_type=sa.Numeric(20, 6))
    op.alter_column('return_lines', 'commission_margin_pct', type_=sa.Numeric(), existing_type=sa.Numeric(20, 6))

    op.execute("UPDATE sales_documents SET confirmed_at = created_at WHERE status = 'confirmed'")
    op.execute("""
        UPDATE sales_documents AS doc SET confirmed_at = COALESCE(
            (SELECT MIN(move.created_at) FROM stock_moves AS move
             WHERE move.document_id = doc.id AND move.kind = 'dispatch'),
            (SELECT MIN(payment.created_at) FROM payments AS payment WHERE payment.source_document_id = doc.id))
        WHERE doc.status = 'cancelled'
    """)
    op.execute("""
        UPDATE sales_documents AS doc SET confirmed_at = COALESCE(confirmed_at, created_at)
        WHERE EXISTS (SELECT 1 FROM sales_document_lines AS line
                      WHERE line.document_id = doc.id AND line.commission_has_plan IS NOT NULL)
    """)

    # 0026 solo conocía doc_date. Se descarta esa fecha inventada y se recupera la evidencia de inventario.
    op.execute("UPDATE sales_documents SET cancelled_at = NULL, cancellation_date = NULL WHERE status = 'cancelled'")
    op.execute("UPDATE returns SET cancelled_at = NULL, cancellation_date = NULL WHERE status = 'cancelled'")
    op.execute("""
        WITH evidence AS (
            SELECT document_id, MAX(created_at) AS occurred_at FROM stock_moves
            WHERE kind = 'return' AND note LIKE 'Anulación NE-%' GROUP BY document_id
        )
        UPDATE sales_documents AS doc SET cancelled_at = evidence.occurred_at,
            cancellation_date = CAST(evidence.occurred_at AT TIME ZONE 'America/Caracas' AS DATE)
        FROM evidence WHERE doc.id = evidence.document_id AND doc.status = 'cancelled'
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


def downgrade():
    op.drop_index(op.f('ix_sales_document_lines_commission_plan_id'), table_name='sales_document_lines')
    op.drop_constraint(op.f('fk_sales_document_lines_commission_plan_id_commission_plans'), 'sales_document_lines', type_='foreignkey')
    op.drop_column('sales_document_lines', 'commission_plan_id')
    op.drop_column('returns', 'cancelled_at')
    op.drop_column('sales_documents', 'cancelled_at')
    op.drop_column('sales_documents', 'confirmed_at')
