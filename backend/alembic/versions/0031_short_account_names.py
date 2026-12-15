"""Nombres de cuentas de Tesorería de hasta 80 caracteres.

El banco de cada cobro guarda el nombre de la cuenta en 80 caracteres y Tesorería la busca por ese nombre:
una cuenta con un nombre más largo no se podía usar para cobrar. Los nombres largos se recortan sin repetir
ninguno dentro de la empresa.
"""

from alembic import op
import sqlalchemy as sa


revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None

LIMIT = 80


def short_name(name: str, taken: set[str]) -> str:
    candidate, number = name[:LIMIT].rstrip(), 2
    while candidate.casefold() in taken:
        suffix = f" ({number})"
        candidate, number = name[:LIMIT - len(suffix)].rstrip() + suffix, number + 1
    return candidate


def upgrade():
    bind = op.get_bind()
    rows = bind.execute(sa.text("select id, tenant_id, name from cash_accounts order by tenant_id, name")).all()
    taken: dict = {}
    for row in rows:
        if len(row.name) <= LIMIT:
            taken.setdefault(row.tenant_id, set()).add(row.name.casefold())
    for row in rows:
        if len(row.name) > LIMIT:
            names = taken.setdefault(row.tenant_id, set())
            name = short_name(row.name, names)
            names.add(name.casefold())
            bind.execute(sa.text("update cash_accounts set name = :name where id = :id"), {"name": name, "id": row.id})
    op.alter_column('cash_accounts', 'name', type_=sa.String(LIMIT), existing_type=sa.String(120), existing_nullable=False)


def downgrade():
    # Los nombres recortados no se recuperan: solo vuelve el largo de la columna.
    op.alter_column('cash_accounts', 'name', type_=sa.String(120), existing_type=sa.String(LIMIT), existing_nullable=False)


if __name__ == "__main__":  # autoprueba del recorte
    taken = {"a" * 80}
    assert short_name("a" * 100, set()) == "a" * 80
    assert short_name("a" * 100, taken) == "a" * 76 + " (2)"
    assert short_name("b" * 81, taken) == "b" * 80
    print("ok")
