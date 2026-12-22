"""Own number series for till sales (VD-00001), till origin and VAT choice. Documents already issued keep their NE number."""
from alembic import op
import sqlalchemy as sa

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sales_documents", sa.Column("series", sa.String(4), nullable=False, server_default=""))
    op.add_column("sales_documents", sa.Column("is_till", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("sales_documents", sa.Column("charge_vat", sa.Boolean(), nullable=False, server_default=sa.true()))
    # Ventas de caja anteriores: tienen intento, o un cobro automático que no es el «Contado» de confirmar una nota.
    # Una financiada sin intento ni inicial cobrada no deja rastro y se queda en Notas de entrega.
    op.execute("""
        UPDATE sales_documents d SET is_till = true
        WHERE d.kind = 'invoice' AND (d.client_ref IS NOT NULL OR EXISTS (
            SELECT 1 FROM payments p WHERE p.source_document_id = d.id AND p.tenant_id = d.tenant_id AND p.method <> 'Contado'))
    """)
    op.drop_constraint("uq_sales_documents_tenant_id_kind_number", "sales_documents", type_="unique")
    op.create_unique_constraint("uq_sales_documents_tenant_id_kind_series_number", "sales_documents",
                                ["tenant_id", "kind", "series", "number"])


def downgrade():
    # Sin restricción mientras se renumera: VD-1 pasa por números que aún usan otras VD.
    op.drop_constraint("uq_sales_documents_tenant_id_kind_series_number", "sales_documents", type_="unique")
    # Las ventas de caja vuelven a la numeración NE, después de la última nota de cada empresa.
    op.execute("""
        UPDATE sales_documents d SET number = last.number + ranked.position
        FROM (SELECT id, tenant_id, kind, row_number() OVER (PARTITION BY tenant_id, kind ORDER BY number) AS position
              FROM sales_documents WHERE series <> '') ranked
        JOIN LATERAL (SELECT coalesce(max(number), 0) AS number FROM sales_documents
                      WHERE tenant_id = ranked.tenant_id AND kind = ranked.kind AND series = '') last ON true
        WHERE d.id = ranked.id
    """)
    op.create_unique_constraint("uq_sales_documents_tenant_id_kind_number", "sales_documents", ["tenant_id", "kind", "number"])
    op.drop_column("sales_documents", "charge_vat")
    op.drop_column("sales_documents", "is_till")
    op.drop_column("sales_documents", "series")
