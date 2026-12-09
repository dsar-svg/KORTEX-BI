from typing import Annotated, Literal

from pydantic import AnyHttpUrl, BaseModel, Field, SecretStr, StringConstraints, model_validator

from app.core.sales_channels import SalesChannelRule, normalize_source
from app.models import ERPType, PlanTier, Role

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=320,
                                         pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Password = Annotated[str, StringConstraints(min_length=8, max_length=256)]
Module = Literal["pulso", "ventas", "clientes", "finanzas", "inventario", "agente", "facturacion", "almacen"]


class Login(BaseModel):
    email: Email
    password: Annotated[str, StringConstraints(max_length=256)]


class ChangePassword(BaseModel):
    current_password: Annotated[str, StringConstraints(max_length=256)]
    new_password: Annotated[str, StringConstraints(min_length=16, max_length=256)]


class MemberConfig(BaseModel):
    full_name: Name
    role: Literal[Role.AREA_MANAGER, Role.SALES_REP]
    erp_salesperson_name: Name | None = None
    allowed_modules: list[Module] = Field(default_factory=list, max_length=6)
    allowed_warehouses: list[Name] = Field(default_factory=list, max_length=200)
    company_warehouses: dict[str, Annotated[list[Name], Field(max_length=200)]] | None = Field(default=None, max_length=5)
    can_view_margins: bool = False


class MemberCreate(MemberConfig):
    email: Email
    password: Password


class SalesChannelConfig(BaseModel):
    has_dual_sales_channels: bool = True
    sales_channel_rule: SalesChannelRule = SalesChannelRule.JOURNAL_POS
    wholesale_erp_values: list[Name] = Field(default_factory=list, max_length=50)
    retail_erp_values: list[Name] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def disjoint_sources(self):
        if set(map(normalize_source, self.wholesale_erp_values)) & set(map(normalize_source, self.retail_erp_values)):
            raise ValueError("Un valor del ERP no puede pertenecer a ambos canales.")
        return self


class TenantCreate(SalesChannelConfig):
    company_name: Name
    plan_tier: PlanTier
    base_currency: Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{3}$")] = "USD"
    owner_name: Name
    owner_email: Email
    owner_password: Password


class TenantUpdate(SalesChannelConfig):
    plan_tier: PlanTier
    is_active: bool


class DemoTenantUpdate(BaseModel):
    plan_tier: PlanTier
    is_active: bool
    has_dual_sales_channels: bool
    scope: dict[int, Annotated[list[Name], Field(min_length=1, max_length=2)]] = Field(min_length=1, max_length=5)


class ConnectorConfig(BaseModel):
    erp_type: Literal[ERPType.ODOO_17, ERPType.PROFIT_PLUS] = ERPType.ODOO_17  # Excel se crea con la carga del archivo
    url: AnyHttpUrl
    db_name: Name
    username: Name
    api_key: SecretStr | None = Field(default=None, min_length=1, max_length=1024)


class ERPScopeConfig(BaseModel):
    company_ids: list[Annotated[int, Field(gt=0, le=2147483647)]] = Field(min_length=1, max_length=5)
    exclude_intercompany: bool = False
    employee_partner_ids: list[Annotated[int, Field(gt=0, le=2147483647)]] = Field(default_factory=list, max_length=2000)
