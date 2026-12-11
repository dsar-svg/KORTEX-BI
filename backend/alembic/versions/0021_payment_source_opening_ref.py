"""Vínculos que no dependen de textos editables: el cobro automático guarda su nota de origen, el saldo inicial su
referencia y la venta rápida el identificador del intento (para que un reintento no venda dos veces)."""

from alembic import op
import sqlalchemy as sa


revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('payments', sa.Column('source_document_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('payments_source_document_id_fkey', 'payments', 'sales_documents', ['source_document_id'], ['id'],
                          ondelete='SET NULL')
    op.add_column('sales_documents', sa.Column('opening_ref', sa.String(length=300), nullable=True))
    op.add_column('sales_documents', sa.Column('client_ref', sa.String(length=64), nullable=True))
    op.create_unique_constraint('sales_documents_tenant_id_client_ref_key', 'sales_documents', ['tenant_id', 'client_ref'])
    # Cobros automáticos existentes. Ambos casos exigen que el cobro pague solo esa nota, del mismo cliente y empresa.
    single = """(SELECT count(*) FROM payment_allocations a WHERE a.payment_id = p.id) = 1
                AND EXISTS (SELECT 1 FROM payment_allocations a WHERE a.payment_id = p.id AND a.document_id = d.id)
                AND d.tenant_id = p.tenant_id AND d.customer_id = p.customer_id AND d.kind = 'invoice'"""
    # 1) Contado al confirmar: método «Contado» y referencia igual al número de la nota (NE-00012).
    op.execute(f"""
        UPDATE payments p SET source_document_id = d.id FROM sales_documents d
        WHERE p.source_document_id IS NULL AND p.method = 'Contado' AND d.payment_method = 'cash'
          AND p.reference = 'NE-' || CASE WHEN d.number < 100000 THEN lpad(d.number::text, 5, '0') ELSE d.number::text END
          AND {single}
          -- sin ambigüedad: si hubo otro «Contado» con esa referencia (un reemplazo manual), ninguno se enlaza
          AND (SELECT count(*) FROM payments q WHERE q.tenant_id = p.tenant_id AND q.method = 'Contado'
               AND q.reference = p.reference) = 1
          -- una venta rápida tuvo su propio cobro en la misma transacción (aunque luego se anulara): no es un «Contado» automático
          AND NOT EXISTS (SELECT 1 FROM payments q WHERE q.tenant_id = d.tenant_id AND q.created_at = d.created_at AND q.id <> p.id)
    """)
    # 2) Venta rápida: el cobro se creó en la misma transacción que su nota, así que comparten la marca de tiempo.
    op.execute(f"""
        UPDATE payments p SET source_document_id = d.id FROM sales_documents d
        WHERE p.source_document_id IS NULL AND d.created_at = p.created_at AND {single}
    """)
    # Saldos iniciales: solo notas cuya línea es el producto técnico SALDO-INICIAL; la referencia sale de esa línea.
    op.execute("""
        UPDATE sales_documents d SET opening_ref = left(substr(l.description, length('Saldo inicial ') + 1), 300)
        FROM sales_document_lines l JOIN products pr ON pr.id = l.product_id
        WHERE l.document_id = d.id AND pr.sku = 'SALDO-INICIAL' AND l.description LIKE 'Saldo inicial %'
    """)


def downgrade():
    op.drop_constraint('sales_documents_tenant_id_client_ref_key', 'sales_documents', type_='unique')
    op.drop_column('sales_documents', 'client_ref')
    op.drop_column('sales_documents', 'opening_ref')
    op.drop_constraint('payments_source_document_id_fkey', 'payments', type_='foreignkey')
    op.drop_column('payments', 'source_document_id')
