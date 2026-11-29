# KÓRTEX

**Claridad en tus datos.**

Iconos de interfaz: [Solar Bold Duotone, de 480 Design](https://icon-sets.iconify.design/solar/), con licencia [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Monorepo de analítica ejecutiva multiempresa. FastAPI sincroniza Odoo 17 con el esquema unificado de PostgreSQL. Next.js consume la API y el Agente Estratega consulta las mismas tablas con permisos de empresa, almacén y margen.

```text
backend/
├── alembic/versions/
├── app/
│   ├── adapters/
│   ├── ai_agent/
│   ├── api/
│   ├── core/
│   ├── models/
│   ├── schemas/
│   └── services/
└── seed.py
frontend/
└── src/
    ├── app/
    ├── components/
    └── lib/
stitch-reference/
```

## Inicio local

Requisitos: Python 3.11+, Node.js 20.9+ y PostgreSQL 17. El contenedor de desarrollo publica PostgreSQL en `127.0.0.1:5433`. También puedes usar una instancia local con un `DATABASE_URL` propio.

```powershell
docker compose up -d postgres
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Coloca los valores generados en `JWT_SECRET` y `ERP_FERNET_KEY` en `backend/.env`. Solo habilita `DEMO_ENABLED` en una base dedicada a la demostración. Agrega `OPENAI_API_KEY` para usar el agente. Puedes cambiar `OPENAI_MODEL` por un modelo compatible con llamadas de herramientas y respuesta JSON.

```powershell
python -m alembic upgrade head
python seed.py
python -m uvicorn app.main:app --port 8000
```

En otra terminal, desde la raíz del proyecto:

```powershell
cd frontend
npm ci
npm run dev
```

- Aplicación en [localhost:3000/login](http://localhost:3000/login).
- OpenAPI en [localhost:8000/docs](http://localhost:8000/docs).
- Si FastAPI corre en otro puerto, define `BACKEND_URL` en `frontend/.env.local`.
- Los roles de cliente y el plan se comprueban en cada petición. Una lista de almacenes vacía limita a gerentes y vendedores a cero almacenes. Dirección tiene acceso a todos.
- La sesión web usa una cookie HttpOnly. La API de FastAPI acepta el JWT en `Authorization: Bearer`.

## Cuentas demo

| Cuenta | Correo | Contraseña |
|---|---|---|
| Superadmin | `admin@kortex.com` | `Admin1234!` |
| Dirección Ferretería | `dueno@ferreteria.kortex.com` | `Demo1234!` |
| Gerencia Ferretería | `gerente@ferreteria.kortex.com` | `Demo1234!` |
| Ventas Ferretería | `ventas@ferreteria.kortex.com` | `Demo1234!` |
| Dirección TechCore | `dueno@techcore.kortex.com` | `Demo1234!` |
| Gerencia TechCore | `gerente@techcore.kortex.com` | `Demo1234!` |
| Ventas TechCore | `ventas@techcore.kortex.com` | `Demo1234!` |

El seed se puede volver a ejecutar en la misma base. Actualiza los nombres y correos de las cuentas demo ya instaladas y conserva su historial. Si la base existente usa otro nombre, usuario o volumen de PostgreSQL, conserva su `DATABASE_URL` y su volumen para reutilizarla.

## Canales de venta por empresa

En `/superadmin/tenants`, activa la segmentación y elige el origen de los canales en Odoo 17. Escribe un nombre del ERP por línea para Al Mayor y Al Detal. Después de cambiar la regla o los nombres, vuelve a sincronizar. Las facturas sin una coincidencia inequívoca se incluyen en **Todos**. La comparativa de Ventas conserva ambos canales para la fecha y el almacén seleccionados.

En instalaciones existentes, ejecuta `alembic upgrade head` desde `backend`. En la base de demostración, vuelve a ejecutar `python seed.py` para clasificar las facturas de Ferretería Industrial KÓRTEX. TechCore tiene la segmentación desactivada.

## Suscripciones y setup ERP

Dirección consulta el plan activo y las tarifas en **Suscripción y Facturación** (`/suscripcion`). La consola SuperAdmin muestra los mismos planes al crear o editar una empresa y calcula el pago único del ERP según el plan y la complejidad elegida. Tier 3 muestra el rango de cotización en USD.

| Plan | Mensual | Anual |
|---|---:|---:|
| Pulso | $69 | $690 |
| Brújula · Más Popular | $139 | $1,390 |
| Estratega | $249 | $2,490 |

## Operación

En `/superadmin`, registra la empresa con su cuenta de dirección y guarda las credenciales del ERP. La cuenta de Odoo debe poder leer facturas contabilizadas, productos, ubicaciones, existencias y, cuando estén instalados, los módulos de ventas y almacén. La sincronización importa una instantánea de la compañía predeterminada del usuario de Odoo y reemplaza los datos de esa empresa en una transacción. Las facturas sin un almacén de origen inequívoco aparecen únicamente para dirección sin filtro de almacén.

El conector protege la clave API con AES-256-GCM dentro de un token Fernet autenticado. Las tablas auxiliares de Finanzas guardan saldos de bancos y caja, vencimientos de proveedores y fechas de pago conciliadas. Los saldos y las salidas globales están disponibles para dirección en la vista de todos los almacenes. La cartera muestra saldos actualizados de facturas emitidas hasta el final del período seleccionado. El adaptador Profit Plus define el contrato para la futura implementación SQL Server.

## Verificación

```powershell
# Desde backend
python -m compileall -q app alembic seed.py
python -m alembic check

# Desde frontend
npm run typecheck
npm run build
```
