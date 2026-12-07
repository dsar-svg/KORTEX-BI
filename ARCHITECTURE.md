# Arquitectura del Sistema - KÓRTEX (SaaS Multi-ERP)

> **Claridad en tus datos.**

## 1. Visión General del Producto
**KÓRTEX** es una plataforma SaaS B2B de analítica ejecutiva e inteligencia de negocios diseñada para empresas comerciales (ferreterías, distribuidoras de tecnología y retail/mayoristas). El sistema extrae datos desde distintos ERPs mediante onboarding asistido ("White-Glove"), los normaliza en un modelo de datos unificado en PostgreSQL y los presenta en un dashboard ejecutivo con control granular de roles, planes comerciales y un Agente de IA conversacional.

## 2. Stack Tecnológico Obligatorio
- **Frontend:** Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui, Solar Bold Duotone con Iconify, Recharts.
- **Referencia Visual:** Seguir estrictamente `kortex_design_system.md` y los prototipos HTML exportados de Stitch (Paleta: Azul Cobalto `#0F4C81`, Verde Teal `#0D9488`, fondo `#F8FAFC`, tarjetas `#FFFFFF` con `rounded-2xl`, cero tonos violeta/púrpura).
- **Backend & Conectores:** Python 3.11+, FastAPI, SQLAlchemy (Async), Pydantic v2, Pandas.
- **Base de Datos Central:** PostgreSQL (Multi-tenant aislado estrictamente por `tenant_id`).
- **Seguridad:** JWT con RBAC (Role-Based Access Control) + encriptación AES-256 (Fernet) para credenciales de ERPs.
- **Agente de IA (Plan Estratega):** OpenAI / Anthropic SDK mediante Tool Calling restringido exclusivamente a consultas SQL de solo lectura (`SELECT`) con inyección obligatoria de `WHERE tenant_id = :current_tenant_id`.

---

## 3. Patrón de Diseño Crítico: "Traductor Universal Multi-ERP" (Adapter Pattern)
El frontend, el motor de KPIs y el Agente de IA **NUNCA** consultan el ERP directamente. Todo pasa por una capa de normalización:
`[ERP Origen (Odoo 17 / Profit Plus)] -> [Adaptador Específico] -> [Esquema Unificado PostgreSQL] -> [API / Frontend / IA]`

### Estructura de Carpetas del Monorepo
```text
/
├── stitch-reference/             # Referencia visual exportada de Google Stitch
├── frontend/                     # Next.js + Tailwind + shadcn/ui
│   ├── src/
│   │   ├── app/
│   │   │   ├── (client)/         # Espacio del cliente
│   │   │   │   ├── dashboard/    # Pulso Ejecutivo
│   │   │   │   ├── ventas/       # Ventas y Rentabilidad
│   │   │   │   ├── finanzas/     # Finanzas y Cartera
│   │   │   │   ├── inventario/   # Inventario y Rotación
│   │   │   │   ├── agente/       # Agente Estratega (Chat centrado estilo Claude/ChatGPT)
│   │   │   │   ├── equipo/       # Gestión de usuarios internos (solo owner_admin)
│   │   │   │   └── suscripcion/  # Plan activo y tarifas en USD (solo owner_admin)
│   │   │   └── (superadmin)/     # Consola Interna KÓRTEX (/superadmin)
│   │   │       ├── tenants/      # Creación de empresas y asignación de planes
│   │   │       └── conectores/   # Configuración de credenciales Odoo 17 / Profit Plus y logs
│   │   ├── components/
│   │   │   ├── ui/               # Componentes base shadcn/ui
│   │   │   ├── layout/           # Sidebar (sin selector de industria), Header con filtro de fechas/almacén
│   │   │   ├── kpi-cards/        # Tarjetas ejecutivas con indicadores de tendencia
│   │   │   └── charts/           # Gráficas Recharts (Area, Bar, Donut)
│   │   └── lib/                  # Cliente API, auth guards por rol, formateadores USD
├── backend/                      # FastAPI
│   ├── app/
│   │   ├── core/                 # Config, JWT Auth, RBAC Dependencies, Encriptación AES-256
│   │   ├── models/               # Tablas SQLAlchemy (Esquema Unificado + Users/Roles)
│   │   ├── schemas/              # Contratos Pydantic estándar
│   │   ├── adapters/             # Conectores ERP
│   │   │   ├── base.py           # Clase abstracta ERPAdapter
│   │   │   ├── odoo17.py         # Implementación XML-RPC / JSON-RPC para Odoo 17
│   │   │   └── profit_plus.py    # Placeholder estructural para futuro conector SQL Server
│   │   ├── services/
│   │   │   ├── sync_service.py   # Orquestador de sincronización y upsert en PostgreSQL
│   │   │   └── kpi_service.py    # Lógica de cálculo de métricas filtradas por rol/sucursal
│   │   └── ai_agent/             # Agente analítico (Plan Estratega)
```

---

## 4. Arquitectura de Roles y Control de Acceso (RBAC)

El sistema separa completamente la administración técnica interna (realizada exclusivamente por el equipo de KÓRTEX) de la operación diaria del cliente:

### Mundo A: Consola Interna (`superadmin`)
* **`superadmin` (Equipo Técnico KÓRTEX):**
  * Único rol con acceso a `/superadmin`.
  * Crea y suspende empresas (`tenants`), define el plan activo (`pulso`, `brujula`, `estratega`) y crea el usuario `owner_admin` inicial.
  * Configura y prueba las conexiones con el ERP (URL de Odoo 17, DB, API Key), fuerza sincronizaciones manuales y monitorea logs de salud.
  * *Nota:* El cliente final nunca ve formularios de credenciales ni configuraciones técnicas de ERP.

### Mundo B: Espacio del Cliente (Aislado por `tenant_id`)
1. **`owner_admin` (Dueño / Director General):**
   * Acceso total al 100% de módulos habilitados en su plan, todas las sucursales/almacenes, márgenes reales de utilidad y saldos bancarios.
   * Puede crear y gestionar usuarios internos de su empresa (`area_manager` y `sales_rep`).
   * Acceso completo al **Agente Estratega** (en plan `estratega`).
2. **`area_manager` (Gerente de Área / Jefe de Compras / Administrador):**
   * Acceso granular configurable mediante `allowed_modules` (ej. `["inventario", "ventas"]`) y `allowed_warehouses`.
   * Puede ocultar información sensible como márgenes globales o saldos de bancos si el `owner_admin` lo restringe (`can_view_margins: boolean`).
3. **`sales_rep` (Vendedor / Ejecutivo Comercial):**
   * Acceso limitado a `/ventas` y `/finanzas` (solo gestión de cobranza).
   * **Filtro automático a nivel de consulta SQL (Row-Level Security):** Todas las consultas se filtran obligatoriamente por su `erp_salesperson_name` vinculado, mostrando únicamente sus propias ventas, sus clientes y sus facturas vencidas por cobrar.

---

## 5. Esquema de Base de Datos Unificado (PostgreSQL)

1. **`tenants`**:
   * `id` (UUID PK), `company_name`, `plan_tier` (`pulso` | `brujula` | `estratega`), `base_currency` (default `USD`), `is_active` (bool), `created_at`.
2. **`users`**:
   * `id` (UUID PK), `tenant_id` (UUID FK, `NULL` solo para `superadmin`), `email`, `hashed_password`, `full_name`, `role` (`superadmin` | `owner_admin` | `area_manager` | `sales_rep`), `erp_salesperson_name` (nullable, usado para filtrar datos de `sales_rep`), `allowed_modules` (JSONB), `allowed_warehouses` (JSONB), `can_view_margins` (bool).
3. **`erp_connections`** *(Gestionado solo por `superadmin`)*:
   * `id`, `tenant_id`, `erp_type` (`odoo_17` | `profit_plus`), `url`, `db_name`, `username`, `encrypted_api_key`, `last_sync_at`, `sync_status` (`healthy` | `error`), `last_error_message`.
4. **`unified_products`**:
   * `id`, `tenant_id`, `external_id`, `sku`, `name`, `category`, `cost_price`, `sale_price`, `current_stock`, `last_sale_date`.
5. **`unified_invoices`**:
   * `id`, `tenant_id`, `external_id`, `invoice_number`, `customer_name`, `salesperson_name`, `warehouse_name`, `invoice_date`, `due_date`, `total_amount`, `amount_due`, `total_margin`, `status` (`paid` | `open` | `overdue`).
6. **`unified_invoice_lines`**:
   * `id`, `tenant_id`, `invoice_id`, `product_id`, `quantity`, `unit_price`, `unit_cost`, `subtotal`, `line_margin`.

---

## 6. Reglas de Extracción Específicas para Odoo 17 (`odoo17.py`)
- Autenticación vía `xmlrpc.client` (`/xmlrpc/2/common` y `/xmlrpc/2/object`).
- **Facturas (`account.move`):** Filtrar `move_type = 'out_invoice'` y `state = 'posted'`. No aplicar cálculos de diferencial cambiario; respetar los montos facturados y el `amount_residual` en la moneda base configurada en Odoo.
- **Cálculo de Margen:** Si la línea (`account.move.line`) no trae margen calculado, calcularlo en el adaptador como: `(price_unit - product.standard_price) * quantity`.
- **Inventario (`stock.quant`):** Filtrar ubicaciones internas (`usage = 'internal'`) y restar `reserved_quantity` de `quantity` para obtener disponibilidad real por almacén.

---

## 7. Lógica de Planes y Feature Flags
| Plan | Mensual | Anual | Alcance comercial |
|---|---:|---:|---|
| Pulso | $105 | $1,050 | 1 razón social y 1 almacén, sincronización cada 24 h, Pulso Ejecutivo, Ventas Top 10, cartera vencida (+30 días), días hasta liquidar una factura, hasta 3 usuarios |
| Brújula · Más Popular | $210 | $2,100 | Todo Pulso, hasta 2 razones sociales y múltiples almacenes, sincronización cada 4 h, Inventario y Rotación, Clientes, proyección de caja a 30 días, días entre abonos, cobro ponderado por monto y días de pago a proveedores, hasta 10 usuarios con roles granulares |
| Estratega | $375 | $3,750 | Todo Brújula, hasta 5 razones sociales y múltiples almacenes, sincronización cada 30 min, Planificador de Caja a 30, 60 y 90 días por razón social con escenarios de atraso, Agente Estratega con IA conversacional ilimitada, usuarios ilimitados y soporte VIP |

El catálogo en `backend/app/core/plans.py` reúne las tarifas en USD, los límites de usuarios, los módulos habilitados y las condiciones comerciales. La vista `/suscripcion` usa `GET /api/billing/subscription` con acceso de `owner_admin`. La consola consulta `GET /api/superadmin/pricing` para el selector y el setup único.

La migración `0009` agrega `invoice_receipts` y `vendor_settlements`. Odoo aporta conciliaciones bancarias y de caja en cada sincronización. Los abonos de una factura se agrupan por fecha. Los indicadores de pago a proveedores y el planificador de caja se limitan a Dirección. `GET /api/analytics/finanzas/planificador` requiere Estratega y calcula un escenario para una razón social a partir de saldos y vencimientos del ERP.

| Complejidad del ERP | Pulso | Brújula | Estratega |
|---|---:|---:|---:|
| Tier 1 · Nube / API (Odoo 17) | $225 | $375 | $525 |
| Tier 2 · Servidor local SQL (Profit Plus / Galac) | $420 | $570 | $720 |
| Tier 3 · Legacy / Multi-base compleja (Saint / SAP B1) | $600–$1,050 | $600–$1,050 | $600–$1,050 |
| Sin sistema administrativo (Excel / POS / cuadernos) | $600–$1,050 | $600–$1,050 | $600–$1,050 |
