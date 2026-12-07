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
docker compose -f compose.dev.yaml up -d postgres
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

## Despliegue en Coolify

En tu proyecto y entorno de producción de Coolify, crea una aplicación desde `dsar-svg/KORTEX-BI` con la rama `main`. Si el repositorio es privado, conecta una GitHub App con acceso al repo o una deploy key de solo lectura. Selecciona **Docker Compose** como estrategia de compilación, `/` como **Base Directory** y `/compose.coolify.yaml` como **Docker Compose Location**. Usa el modo administrado por Coolify para que configure su proxy. [Configuración de Compose en Coolify](https://coolify.io/docs/applications/builds/docker-compose)

Apunta dos subdominios al VPS. En **Domains**, agrega cada dominio con protocolo HTTPS y puerto interno `3000`. Selecciona el servicio `client` para `app.tudominio.com` y el servicio `admin` para `admin.tudominio.com`. Los usuarios entran por HTTPS en el puerto estándar. FastAPI y PostgreSQL quedan accesibles dentro de la red del stack. [Dominios en Coolify](https://coolify.io/docs/core/networking/domains)

Para publicar la landing, crea una aplicación independiente desde la misma rama con **Docker Compose**, directorio base `/` y archivo `/compose.landing.yaml`. Asigna `https://kortexbi.tech` al servicio `landing` con puerto interno `3000` y apunta el registro `A` del dominio raíz a la IP pública de Coolify. La landing arranca sin base de datos ni variables obligatorias. El enlace al portal dirige a `https://app.kortexbi.tech/login` de forma predeterminada. Define `KORTEX_PORTAL_URL` si el portal usa otro dominio.

En **Environment Variables**, agrega `POSTGRES_PASSWORD`, `JWT_SECRET` y `ERP_FERNET_KEY` como variables de ejecución. Genera los valores con OpenSSL en el mismo orden:

```bash
openssl rand -hex 32
openssl rand -hex 48
openssl rand -base64 32 | tr '+/' '-_'
```

Conserva estos valores entre despliegues. Si migras una instalación con conectores, recupera su clave Fernet original. Agrega `OPENAI_API_KEY` si vas a usar el Agente Estratega.

Pulsa **Deploy**. El servicio `api` aplica las migraciones antes de iniciar FastAPI. Cuando termine, abre la terminal del contenedor `api` y crea la cuenta inicial:

```bash
python create_superadmin.py soporte@tudominio.com
```

La terminal solicita una contraseña. Accede a `https://admin.tudominio.com/login`, registra la empresa y sincroniza el ERP. Después verifica el usuario de dirección en `https://app.tudominio.com/login`. Para comprobar el arranque, abre `/api/health` en ambos dominios. Ambos deben devolver `{"status":"ok"}`.

## Despliegue con Docker Compose y Caddy

Para un VPS donde administras el proxy con este repositorio, usa Docker Compose v2.20.3 o superior. Apunta dos subdominios al VPS y permite tráfico TCP en los puertos 80 y 443. Caddy sirve HTTPS y dirige cada dominio a su propio servicio web. FastAPI y PostgreSQL comparten la red de Compose, con Alembic ejecutándose antes de iniciar FastAPI.

```bash
git clone https://github.com/dsar-svg/KORTEX-BI.git
cd KORTEX-BI
umask 077
cat > .env <<EOF
KORTEX_CLIENT_HOST=app.tudominio.com
KORTEX_ADMIN_HOST=admin.tudominio.com
POSTGRES_PASSWORD=$(openssl rand -hex 32)
JWT_SECRET=$(openssl rand -hex 48)
ERP_FERNET_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
OPENAI_API_KEY=
EOF
```

Edita los dos dominios y agrega `OPENAI_API_KEY` si vas a usar el Agente Estratega. Genera el archivo una sola vez. Guarda una copia cifrada de `.env` junto con tus respaldos, ya que la clave Fernet permite recuperar las credenciales de Odoo. Si ya tienes una base con datos reales, restaura una copia en el nuevo PostgreSQL antes de lanzar las migraciones y conserva la clave Fernet anterior.

```bash
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps -a
docker compose logs api
docker compose exec api python create_superadmin.py soporte@tudominio.com
```

El comando solicita la contraseña en la terminal. Entra en el dominio de administración por `/login`, registra la primera empresa y prueba su conexión a Odoo. Usa **Sincronizar ahora** para importar las facturas y prueba el usuario de dirección en el dominio de clientes. La producción arranca con las cuentas demo deshabilitadas. La sincronización ERP disponible desde la consola es manual.

Para actualizar, respalda PostgreSQL antes de aplicar cambios que incluyan migraciones:

```bash
docker compose exec -T postgres pg_dump -U kortex -Fc kortex > "kortex-$(date +%F-%H%M).dump"
git pull --ff-only
docker compose up -d --build --wait
docker compose ps -a
```

Verifica que `https://app.tudominio.com/api/health` y `https://admin.tudominio.com/api/health` devuelvan `{"status":"ok"}`. Usa `docker compose logs --tail=100 caddy client admin api` si falla el arranque. Conserva el volumen `postgres_data` al actualizar.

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

## Razones sociales, permisos y exclusiones

En **SuperAdmin → Conectores ERP**, guarda las credenciales, prueba la conexión y selecciona las razones sociales en **Alcance de la sincronización**. Pulso permite una, Brújula dos y Estratega hasta cinco. Las razones sociales de un mismo espacio KÓRTEX deben usar su moneda base. Revisa el impacto de las exclusiones para ventas entre compañías del grupo o a contactos de empleados, guarda el alcance y sincroniza.

Las exclusiones afectan ventas, márgenes, rankings y consultas comerciales del agente. La cartera e inventario conservan las operaciones reales. El administrador del cliente asigna razones sociales y almacenes en **Equipo**. Al migrar un conector previo, selecciona el alcance, sincroniza y confirma los permisos de los usuarios antes de entregarles acceso a las nuevas razones sociales.

Desde **SuperAdmin → Empresas → Usuarios**, soporte puede restablecer una contraseña. La clave temporal se muestra al terminar la operación, invalida las sesiones previas y debe cambiarse al iniciar sesión.

Los reportes y las respuestas del Agente Estratega permiten descargar Excel y PDF con sus gráficas. En las tarjetas con **Ver detalle** se abre el desglose para los filtros seleccionados.

## Clientes y retención

**Clientes** está disponible desde Brújula. Filtra por período, razón social, almacén y canal. El estado se calcula al cierre elegido. Un cliente activo compró en los últimos 30 días. Un cliente recurrente tiene al menos dos facturas en los últimos 365 días y entra en riesgo cuando supera 60 días sin compras. El indicador de clientes activos cuenta los que compraron durante el período del reporte. Abre una fila para consultar su historial mensual y sus cinco productos más comprados por unidades.

## Alertas y resúmenes con n8n

Agrega estas variables al entorno de ejecución de la API. En Coolify aparecen en **Environment Variables** al recargar el Compose.

| Variable | Valor |
|---|---|
| `N8N_WEBHOOK_ALERTS_URL` | URL de producción del webhook POST de n8n |
| `N8N_WEBHOOK_ALERTS_SECRET` | Secreto de las alertas salientes. Usa el mismo valor en la credencial Header Auth del webhook, con el encabezado `X-KORTEX-WEBHOOK-KEY`. |
| `N8N_INTERNAL_API_KEY` | Secreto generado con `openssl rand -hex 32`. Configura el mismo valor como credencial de encabezado en n8n. |
| `KORTEX_DASHBOARD_URL` | URL HTTPS completa del tablero de clientes, por ejemplo `https://app.tudominio.com/dashboard` |
| `OPENAI_API_KEY` | Clave para generar el análisis de los resúmenes Estratega. Los KPIs siguen disponibles si falla la IA. |

Las cuentas de dirección activan su correo en **Configuración → Notificaciones por correo**. Pulso tiene la opción bloqueada. Brújula admite el resumen semanal y alertas operativas. Estratega admite también el resumen diario y alertas de anomalías. El resumen semanal usa la última semana cerrada de lunes a domingo y el diario usa el día anterior, en hora de Caracas.

1. En **KÓRTEX · Alertas operativas y de Estratega**, vincula la credencial Header Auth al nodo **Recibir alerta de KÓRTEX**. Guarda la URL de producción que muestra ese nodo en `N8N_WEBHOOK_ALERTS_URL`. El botón **Probar Webhook n8n** comprueba la recepción sin generar correos. [Webhook de n8n](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/)
2. En los dos flujos de resúmenes, configura `https://app.tudominio.com/api/integrations/n8n/pending-digests` en **Consultar resúmenes de KÓRTEX**, usando el dominio real del portal y una credencial Header Auth con `X-N8N-API-KEY`. El resumen semanal sale los lunes a las **7:30 a. m.** y el diario a la misma hora, en `America/Caracas`. [Programación en n8n](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.scheduletrigger/)
3. Vincula la misma credencial **Gmail OAuth2** a **Enviar correo por Gmail** en los tres flujos. La tabla **KORTEX Entregas por correo** registra el ID de Gmail por evento o resumen y destinatario después de cada envío. Prueba con datos de ejemplo antes de publicar los flujos y habilitar notificaciones en los clientes reales. [Gmail OAuth2 en n8n](https://docs.n8n.io/integrations/builtin/credentials/google/oauth-single-service/)

Las alertas se detectan sobre cada sincronización exitosa. El stock crítico identifica productos del 20 % superior por unidades en su almacén, con al menos cinco unidades vendidas en 30 días y disponibilidad igual a cero o negativa. La alerta de cartera detecta facturas pendientes que superaron 30 días desde su vencimiento. En Estratega, el margen se compara entre dos ventanas cerradas de 30 días con al menos cinco facturas en cada una y dispara si cae 10 puntos porcentuales o más. La cola reintenta entregas fallidas hasta ocho veces.

## Suscripciones y setup ERP

Dirección consulta el plan activo y las tarifas en **Suscripción y Facturación** (`/suscripcion`). La consola SuperAdmin muestra los mismos planes al crear o editar una empresa y calcula el pago único del ERP según el plan y la complejidad elegida. Tier 3 muestra el rango de cotización en USD.

| Plan | Mensual | Anual | Finanzas |
|---|---:|---:|---|
| Pulso | $105 | $1,050 | Cartera vencida y días promedio hasta liquidar una factura |
| Brújula · Más Popular | $210 | $2,100 | Proyección de caja a 30 días, días entre abonos, cobro ponderado por monto y días de pago a proveedores |
| Estratega | $375 | $3,750 | Todo Brújula y Planificador de Caja a 30, 60 y 90 días por razón social con escenarios de atraso |

## Capital de trabajo y planificación de caja

En **Finanzas y Cartera**, los días hasta liquidar una factura se calculan sobre facturas liquidadas. Los días entre abonos comparan fechas consecutivas de una misma factura y agrupan los abonos del mismo día. El cobro ponderado mide cuántos días tarda cada monto conciliado en entrar desde la emisión. Los días de pago a proveedores se muestran a Dirección por razón social. Los indicadores nuevos requieren la migración `0009` y una sincronización que tenga acceso de lectura a las conciliaciones de Odoo.

En **Estratega**, el **Planificador de Caja** parte del saldo contabilizado de una razón social. Proyecta las facturas pendientes por vencimiento, incorpora los pagos a proveedores ya vencidos en la primera semana y permite simular atrasos de cobro. Muestra la cartera ya vencida aparte y deja el saldo proyectado vacío cuando faltan el saldo inicial o los vencimientos de proveedores.

El simulador de ventas financiadas está en la web pública (`/#demo-caja`) y en el portal (**Finanzas y Cartera → Demo de ventas financiadas**). El portal exige iniciar sesión y tener acceso a Finanzas. Usa datos ficticios y funciona sin conectar un ERP ni cargar archivos. Compara el adelanto semanal con el cobro directo de cuotas. Selecciona un atraso de siete días para ver un faltante en la primera semana y marca el primer depósito como conciliado para ver cómo reemplaza el cobro previsto.

### Siguiente etapa

1. **Ventas financiadas en Estratega.** Validar los CSV de transacciones y liquidaciones del Portal de Aliados de Cashea con un comercio piloto. Configurar por RIF y sucursal la modalidad de cobro, sea por cuotas directas o adelanto semanal. Vincular las operaciones con su factura en el ERP y registrar inicial, cuotas, comisiones, liquidación neta y fecha de depósito en su moneda original. Cada depósito conciliado debe sustituir su previsión en el flujo, incluso si el archivo se importa de nuevo. Las operaciones que todavía no tengan correspondencia quedan visibles para revisión. [Portal de Aliados de Cashea](https://www.cashea.app/preguntas-frecuentes/c/portal-web-de-aliados)
2. **Ciclo de conversión de efectivo desde Brújula.** Obtener inventario histórico al costo, saldos históricos de cartera y proveedores y registros de ventas y compras a crédito. Calcular días de inventario, cobro y pago con el mismo período, moneda y razón social. El ciclo suma los días de inventario y cobro y resta los días de pago. Si faltan datos, mostrar el dato faltante y mantener la cobertura estimada y los tiempos observados como indicadores separados.

## Operación

En `/superadmin`, registra la empresa con su cuenta de dirección y guarda las credenciales del ERP. La cuenta de Odoo debe poder leer facturas contabilizadas, productos, ubicaciones, existencias y, cuando estén instalados, los módulos de ventas y almacén. Cada sincronización reemplaza los datos de las razones sociales seleccionadas en una transacción. Las facturas sin un almacén de origen inequívoco aparecen únicamente para dirección sin filtro de almacén.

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
