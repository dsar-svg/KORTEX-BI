from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.sales_channels import SalesChannelRule
from app.core.sales_exclusions import excluded_contact_ids
from app.models.base import Base, Identity, TenantScoped, enum_column

DEMO_TENANT_ID = UUID("8347e2c7-83c8-47c2-b51f-df7412cadf99")


class PlanTier(StrEnum):
    PULSO = "pulso"
    BRUJULA = "brujula"
    ESTRATEGA = "estratega"


class Role(StrEnum):
    SUPERADMIN = "superadmin"
    OWNER_ADMIN = "owner_admin"
    AREA_MANAGER = "area_manager"
    SALES_REP = "sales_rep"


class ERPType(StrEnum):
    ODOO_17 = "odoo_17"
    PROFIT_PLUS = "profit_plus"
    EXCEL = "excel"


class SyncStatus(StrEnum):
    HEALTHY = "healthy"
    ERROR = "error"


class Tenant(Identity, Base):
    __tablename__ = "tenants"
    __table_args__ = (
        sa.CheckConstraint("sales_channel_rule IN ('journal_pos', 'sales_team', 'pricelist')", name="sales_channel_rule"),
        sa.CheckConstraint("product_type IN ('erp', 'connected')", name="product_type"),
        sa.CheckConstraint("extra_users >= 0", name="extra_users"),
        sa.CheckConstraint("ai_packages >= 0 AND (ai_packages = 0 OR plan_tier = 'estratega')", name="ai_packages"),
        sa.CheckConstraint("extra_entities >= 0", name="extra_entities"),
        sa.CheckConstraint("single_channel IN ('retail', 'wholesale')", name="single_channel"),
        sa.CheckConstraint("paid_seats >= 8", name="paid_seats"),
        sa.CheckConstraint("valuation_method IN ('average', 'fifo', 'lifo')", name="valuation_method"),
    )

    extra_users: Mapped[int] = mapped_column(server_default="0")
    ai_packages: Mapped[int] = mapped_column(server_default="0")
    extra_entities: Mapped[int] = mapped_column(server_default="0")
    legacy_channels: Mapped[bool] = mapped_column(server_default=sa.false())
    financing_enabled: Mapped[bool] = mapped_column(server_default=sa.false())
    single_channel: Mapped[str] = mapped_column(sa.String(10), server_default="retail")

    @property
    def permits_financing(self) -> bool:
        return self.product_type == "erp" and (self.plan_tier != PlanTier.PULSO or self.financing_enabled)

    product_type: Mapped[str] = mapped_column(sa.String(12), server_default="erp")
    paid_seats: Mapped[int] = mapped_column(sa.Integer, server_default="8")
    company_name: Mapped[str] = mapped_column(sa.String(240))
    valuation_method: Mapped[str] = mapped_column(sa.String(10), server_default="average")
    plan_tier: Mapped[PlanTier] = mapped_column(enum_column(PlanTier, "plan_tier"))
    base_currency: Mapped[str] = mapped_column(sa.String(3), server_default="USD")
    is_active: Mapped[bool] = mapped_column(server_default=sa.true())
    has_dual_sales_channels: Mapped[bool] = mapped_column(default=True, server_default=sa.true())
    sales_channel_rule: Mapped[str] = mapped_column(sa.String(20), server_default=SalesChannelRule.JOURNAL_POS)
    wholesale_erp_values: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'::jsonb"))
    retail_erp_values: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'::jsonb"))
    erp_companies: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'::jsonb"))
    excluded_partner_ids: Mapped[list[int]] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'::jsonb"))
    intercompany_partner_ids: Mapped[list[int]] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'::jsonb"))
    exclude_intercompany: Mapped[bool] = mapped_column(server_default=sa.false())
    demo_data_updated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())

    @property
    def is_demo(self) -> bool:
        return self.id == DEMO_TENANT_ID

    @property
    def sales_exclusion_ids(self) -> list[int]:
        return excluded_contact_ids(self.excluded_partner_ids or (),
                                    (self.intercompany_partner_ids or ()) if self.exclude_intercompany else ())


class User(Identity, Base):
    __tablename__ = "users"
    __table_args__ = (
        sa.CheckConstraint("(role = 'superadmin') = (tenant_id IS NULL)", name="role_tenant"),
        sa.CheckConstraint(
            "role <> 'sales_rep' OR nullif(btrim(erp_salesperson_name), '') IS NOT NULL",
            name="salesperson_required",
        ),
        sa.CheckConstraint("jsonb_typeof(allowed_modules) = 'array'", name="modules_array"),
        sa.CheckConstraint("jsonb_typeof(allowed_warehouses) = 'array'", name="warehouses_array"),
    )

    tenant_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(sa.String(320), unique=True)
    hashed_password: Mapped[str] = mapped_column(sa.Text)
    full_name: Mapped[str] = mapped_column(sa.String(240))
    role: Mapped[Role] = mapped_column(enum_column(Role, "user_role"))
    erp_salesperson_name: Mapped[str | None] = mapped_column(sa.String(240))
    allowed_modules: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'::jsonb"))
    allowed_warehouses: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=sa.text("'[]'::jsonb"))
    company_warehouses: Mapped[dict[str, list[str]] | None] = mapped_column(JSONB(none_as_null=True))
    credential_version: Mapped[int] = mapped_column(server_default="0")
    must_change_password: Mapped[bool] = mapped_column(server_default=sa.false())
    email_digest_frequency: Mapped[str] = mapped_column(sa.String(6), server_default="none")
    email_alerts_enabled: Mapped[bool] = mapped_column(server_default=sa.false())
    can_view_margins: Mapped[bool] = mapped_column(server_default=sa.false())


class AgentQuery(Identity, TenantScoped, Base):
    """Una pregunta, independientemente de las llamadas a herramientas. Sin texto del usuario."""
    __tablename__ = "agent_queries"
    __table_args__ = (sa.Index("ix_agent_queries_tenant_day", "tenant_id", "business_day"),)

    user_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    business_day: Mapped[date]
    # Nulo al confirmar. Si el proceso se interrumpe, la reserva vence sola.
    reserved_until: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class PasswordReset(Identity, Base):
    __tablename__ = "password_resets"

    actor_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    user_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("users.id", ondelete="SET NULL"))
    tenant_id: Mapped[UUID | None] = mapped_column(sa.ForeignKey("tenants.id", ondelete="SET NULL"))
    occurred_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())


class ERPConnection(Identity, TenantScoped, Base):
    __tablename__ = "erp_connections"
    __table_args__ = (sa.UniqueConstraint("tenant_id"),)

    erp_type: Mapped[ERPType] = mapped_column(enum_column(ERPType, "erp_type"))
    url: Mapped[str] = mapped_column(sa.Text)
    db_name: Mapped[str] = mapped_column(sa.String(240))
    username: Mapped[str] = mapped_column(sa.String(320))
    encrypted_api_key: Mapped[str] = mapped_column(sa.Text)
    last_sync_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    sync_status: Mapped[SyncStatus | None] = mapped_column(enum_column(SyncStatus, "sync_status"))
    last_error_message: Mapped[str | None] = mapped_column(sa.Text)


class SyncLog(Identity, Base):
    __tablename__ = "erp_sync_logs"

    connection_id: Mapped[UUID] = mapped_column(sa.ForeignKey("erp_connections.id", ondelete="CASCADE"), index=True)
    occurred_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    action: Mapped[str] = mapped_column(sa.String(24))
    succeeded: Mapped[bool]
    message: Mapped[str] = mapped_column(sa.Text)
