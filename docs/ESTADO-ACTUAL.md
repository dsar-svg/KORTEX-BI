# Estado actual de KÓRTEX

Última actualización del 17 de diciembre de 2026. Análisis de Operación e históricos disponible en local sobre la migración 0035. El **estado de cuenta de la venta financiada** (`d70919b`) y la **validación local del punto 1** (alta Pulso, selector de fuente, migración/reversión y agente IA real) están verificados en navegador.

## Punto de partida al 17 de diciembre de 2026

**Cerrado en local:** Estado de cuenta de la venta financiada y validación funcional local de Pulso, selector de fuente, migración v1 con reversión y agente IA real. Ver [«Validación local del 17/12/2026»](#validación-local-del-17122026) para el detalle.

**Siguiente paso externo:** probar la migración con una exportación real de Treinta/Cashea, configurar el tope de presupuesto en el dashboard de OpenAI (la clave local no tiene scope `api.usage.read`) y comprobar el despliegue en Coolify.

**Próximo desarrollo.** El agente IA y los resúmenes/alertas automáticas ya consultan Operación + históricos cuando la empresa trabaja con KÓRTEX ERP (misma selección de fuente y permisos que los reportes interactivos). Falta validar con datos reales en navegador y desplegar. Ver [orden de trabajo y criterios de aceptación](PENDIENTES.md#orden-de-trabajo).

- **IA y planes.** La migración `0034` incorpora conteo, límites, avisos y paquetes. El agente maneja el error 429 del proveedor. Falta verificar el presupuesto en OpenAI.
- **Conectado.** Estratega usa turnos de media hora entre las 07:00 y las 19:00 más un turno a las 03:00, hora de Caracas. Pulso y Brújula conservan sus intervalos.
- **Migración inicial.** La migración `0035` incorpora las plantillas v1, vista previa, conciliación y reversión por lote. Ver [flujo y límites](PENDIENTES.md#migración-de-ventas-históricas-y-financiadas).
- **Reportes.** Pulso, Ventas, Inventario, Finanzas y Clientes incluyen datos propios y ventas históricas. Ventas por origen distingue el ERP de cada sistema importado. El cambio de reportes no requiere otra migración.

**Verificación local.** Pasaron 42 pruebas (36 únicas y 6 reimportadas), TypeScript y la compilación de producción de Next.js con 51 páginas generadas. La suite automatizada simula OpenAI y el 17/12/2026 también se comprobó una consulta real con `gpt-4.1-mini` en TechCore. El alta Pulso, el selector de fuente y la migración/reversión ya pasaron en navegador. Quedan pendientes los archivos reales de Treinta y Cashea y la comprobación del despliegue. La base local quedó en `0035`. Antes de usar esta versión en otro entorno, respaldar su base, ejecutar `python -m alembic upgrade head` y comprobar `python -m alembic current` desde `backend`.

Para repetir las 42 pruebas con PostgreSQL local, ejecutar desde `backend` en PowerShell con el entorno virtual activo. Las variables habilitan los casos de integración en esquemas temporales.

```powershell
$env:TEST_AI_LOCAL = '1'
$env:TEST_SYNC_LOCAL = '1'
$env:TEST_HISTORY_LOCAL = '1'
python -m unittest scripts.test_plans scripts.test_agent_usage scripts.test_sync_scheduler scripts.test_history scripts.test_operation_reports scripts.test_agent_operations
```

En `frontend`, ejecutar `npx tsc --noEmit` y `npm run build -- --webpack`. El cotizador de Pulso y Estratega es informativo. Antes de cobrar, revisar los contratos Pulso con financiadoras previas y definir el método de cobro.

Este archivo sirve para retomar el trabajo en otra PC. Para el plan general, ver [PLAN-SISTEMA-PROPIO.md](PLAN-SISTEMA-PROPIO.md). Lo bloqueado está en [PENDIENTES.md](PENDIENTES.md).

## Puesta en marcha en otra PC

Sigue "Inicio local" del [README](../README.md). En resumen:

1. Levanta PostgreSQL en `127.0.0.1:5433` con `docker compose -f compose.dev.yaml up -d postgres`. También sirve una instancia propia con su `DATABASE_URL`.
2. Crea `backend/.env` a partir de `backend/.env.example`. Genera `JWT_SECRET` y `ERP_FERNET_KEY` nuevos. El `.env` no está en el repo y no se debe subir.
3. Pon `DEMO_ENABLED=true` solo si la base es de demostración.
4. En `backend`, ejecuta:
   - `python -m pip install -e .`
   - `python -m alembic upgrade head`: la base debe quedar en la migración `0035`.
   - `python seed.py`
5. Arranca la API con `python -m uvicorn app.main:app --port 8000`.
6. En `frontend`, ejecuta `npm ci` y luego `npm run dev`.
7. Abre http://localhost:3000/login. La cuenta demo local es `direccion@demo.kortex.invalid` con contraseña `Demo1234!`.
8. Para el agente de IA, agrega `OPENAI_API_KEY` en `backend/.env` (en la PC actual ya está configurada con `gpt-4.1-mini`; esa clave no incluye permiso de lectura de costos de administración).

Los datos de prueba que se cargaron a mano en la PC anterior no viajan con el repo: notas NE-00001 a NE-00012, recibos y traslados. En la PC nueva hay que crear datos nuevos desde la aplicación.

Verificación rápida:

- Prueba de punta a punta de Operación (107 comprobaciones), con la API y el frontend corriendo:
  - `python scripts/smoke_operations.py` desde `backend`. Crea sus propios productos y clientes, así se puede repetir.
- Prueba de punta a punta de Compras, Cuentas por pagar y Valuación FIFO/LIFO/Promedio:
  - `python scripts/smoke_purchases.py` desde `backend`. Requiere un usuario `owner_admin` y `dueno@techcore.kortex.com` con la clave de `seed.py` para probar el aislamiento entre empresas.
  - `python scripts/smoke_purchases.py --check-admin-surface` con el frontend en `KORTEX_SURFACE=admin`.
- Prueba de punta a punta de Caja, bancos y gastos:
  - `python scripts/smoke_treasury.py` desde `backend`. Crea sus propias cuentas, cobros, pagos, gastos y cierres.
- Prueba de punta a punta de Devoluciones (notas de crédito parciales):
  - `python scripts/smoke_returns.py` desde `backend`. Crea sus propios productos, notas y devoluciones.
- Prueba de punta a punta de Comisiones (tabulador, márgenes, devoluciones, anulaciones, permisos y aislamiento):
  - `python scripts/smoke_commissions.py` desde `backend`. Crea sus propios productos, ventas y tabuladores.
  - `python scripts/smoke_commissions.py --check-admin-surface` con el frontend en `KORTEX_SURFACE=admin`.
  - `python scripts/smoke_financing.py` desde `backend` (en Windows usar `PYTHONIOENCODING=utf-8`). Crea su propia financiadora con niveles, cuenta, producto y cliente; prueba depósitos, concurrencia y la exportación del estado de cuenta. Reutiliza los usuarios `finanzas-cobranzas@demo.kortex.invalid` y `finanzas-vendedor@demo.kortex.invalid`.

- Backend:
  - `python -m app.services.financing`
  - `python -m app.services.migration`
  - `python -m app.services.documents`
  - `python -c "import app.main"`
- Frontend:
  - `npx tsc --noEmit -p .`

## Qué está hecho

### Análisis con datos de Operación

Pulso, Ventas, Inventario, Finanzas y Clientes leen directamente el ERP propio cuando la empresa opera sin una fuente externa publicada. En empresas ERP que también tienen una fuente externa, el administrador puede elegir **KÓRTEX ERP e históricos** en el selector de razón social. Las fuentes se consultan por separado. Conectado y la demo mantienen sus datos publicados.

- Ventas por origen desglosa las notas de entrega confirmadas y cada sistema importado. Las ventas netas excluyen impuestos, aplican descuentos y restan devoluciones y ajustes en su fecha. El ticket usa la cantidad de ventas, sin sumar ajustes. La utilidad bruta descuenta el costo registrado en cada línea. Los históricos en Bs se convierten a USD con la tasa de su documento.
- Los saldos de apertura solo alimentan cartera. Las condiciones de financiación y liquidaciones históricas no generan otra venta. Las cuotas pendientes se muestran aparte del saldo por cobrar a clientes. Al revertir un lote deja de aparecer en las siguientes consultas.
- Inventario muestra el saldo actual valorizado y usa las ventas del período para la rotación. Los históricos se asocian por SKU. Un SKU sin ficha figura en ventas como Histórico y no genera stock.
- Finanzas separa saldos actuales, vencimientos proyectados y movimientos reales del período. El flujo por cuenta incluye saldos iniciales y finales, entradas y salidas en la moneda de la cuenta. La tesorería y las compras globales se muestran al administrador con márgenes y sin filtros de almacén o canal.
- Las vistas, Excel, el agente IA y los resúmenes automáticos comparten la selección de fuente y los permisos.

Para verificar, ejecutar `python -m unittest scripts.test_operation_reports` desde `backend` con `TEST_HISTORY_LOCAL=1` en PostgreSQL local. Las pruebas usan un esquema temporal e incluyen filtros, ventas con IVA y descuentos, devoluciones, cartera, caja, compras, inventario, clientes, separación de fuentes, reversión y lectura de Excel.

### Análisis conectado a Odoo 17 o carga por Excel

- Dashboard, inventario, clientes, planificador de caja y agente de IA.
- Sincronización automática por plan.

### Operación (sistema propio, no depende del ERP)

**Facturación** (`/facturacion`)
- Flujo: cotización → pedido → nota de salida → nota de entrega.
- La cotización solo genera pedidos.
- Cada documento genera un solo hijo vigente de cada tipo. Para rehacerlo hay que anular el anterior.
- Las notas de contado registran el cobro "Contado" al confirmarse.
- Imprimir, PDF y Excel en todos los documentos. El PDF sale de jsPDF en el navegador. El Excel sale del backend, en `POST /facturacion/exportar`.
- El documento abierto queda en la URL (`?doc=`).

**Venta rápida** (`/facturacion/caja`)
- Caja al detal: se escanea o busca el producto y se cobra.
- Se maneja con teclado: flechas, Enter, Esc y Ctrl+Enter.
- Controla la existencia del almacén elegido.
- Calcula el vuelto.
- Recuerda la última forma de pago usada.
- Tiene "Tipo de venta": de contado o con una financiadora, como Cashea. Con financiadora:
  - El cajero crea la orden en la ventana de la financiadora y copia lo que aprobó: nivel del cliente, inicial en USD, cuotas y número de orden (opcional).
  - En caja solo se cobra la inicial, con forma de pago, banco y referencia. Entra a Tesorería en su moneda (caja o banco nombrado).
  - La venta financiada y su calendario se crean solos con esas condiciones.
  - No pasa por cuentas por cobrar.

**Descuento global y redondeo de efectivo en caja** (17–18/12/2026, corregido tras cuatro inspecciones de Codex)
- En Venta rápida (`/facturacion/caja`) hay un campo opcional «Descuento global %» que aplica el mismo porcentaje (hasta 3 decimales, según la columna `Numeric(6,3)`) a todas las líneas, de modo que resumen, carrito y servidor calculan los mismos importes y cada alícuota de IVA conserva su base. La columna «Con IVA» de cada línea se deriva del cálculo exacto del resumen (el residual de presentación va a la línea mayor), así que lo visible siempre suma lo que se cobra. *Desviación acordada del plan inicial:* no se reparte residual a 4 decimales; al aplicar el % por línea puede haber una diferencia de hasta $0,01 entre el descuento global redondeado y la suma de descuentos por línea. Con descuento del 100 % y sin IGTF se registra como **venta bonificada** sin cobro (mueve inventario y queda saldada en CxC).
- En pagos con un componente en efectivo (incluidos pagos mixtos, sin financiadora) hay un selector de paso (`$0,05` o `$0,50` en USD; `Bs 1` o `Bs 5` en bolívares) que redondea el saldo del componente en efectivo tras el IGTF y conserva el efectivo recibido para calcular el vuelto. El monto redondeado queda bloqueado con la etiqueta «· redondeado»; si el múltiplo más cercano es cero, la caja lo impide con un mensaje y el servidor lo rechaza. Para redondear, las demás formas de pago deben tener monto escrito (nada queda en automático salvo el propio efectivo).
- El IGTF grava solo el principal en divisas. Con efectivo en Bs, los pagos en USD traen su impuesto incluido: el servidor reconstruye el par (principal, IGTF) de modo que la nota reproduzca exactamente el mismo impuesto (`igtf_base`), y rechaza importes que no corresponden a ningún principal + 3 % exacto (evita céntimos huérfanos en CxC). El saldo en Bs se calcula en bolívares (`money()` y luego el paso), sin reconvertir desde USD, y el ajuste en USD es la diferencia de los equivalentes **acumulados** en Bs antes y después del redondeo: el orden de los pagos no cambia el total. Con redondeo, el equivalente en USD de todos los abonos en Bs (incluido el efectivo) parte de su redondeo individual y reparte el residual del acumulado sin desviar a nadie más de 2 céntimos (lo que admite el registro de recibos) ni dejar un abono en cero; si no existe un reparto válido, la caja lo explica antes de cobrar en vez de rechazar el recibo después. Al escribir 100 % de descuento se desactivan solos el IGTF y el redondeo, y la bonificación se envía sin pagos ni paso. *Convención de presentación:* `total_bs` es la conversión de referencia del total de la nota; cada cobro se registra en su propia moneda, por lo que sumar las conversiones individuales de pagos en USD con los Bs del efectivo puede diferir un céntimo de Bs de esa referencia sin que haya saldo descuadrado.
- El ajuste de redondeo se persiste en `sales_documents` (`cash_rounding`, `cash_rounding_bs`, `cash_rounding_step`, **migración `0036`**). El servidor valida el importe declarado en su moneda exacta (USD o Bs) y limita los pasos por moneda en ventas nuevas. Con efectivo en USD, el ajuste en Bs es la diferencia entre convertir el total final y el total sin ajuste: `total_bs` siempre equivale a los USD cobrados. Los reintentos comparan el paso persistido, las líneas, la tasa y los cobros sin recalcular fórmulas, así que una venta registrada por una versión anterior (otros pasos, otros criterios de redondeo) se reconoce sin devolver 409. `doc_totals()` centraliza el total en resumen, CxC, consulta de devoluciones y recibo; las devoluciones parciales distribuyen el ajuste proporcionalmente. Si las NC anteriores de una nota ya superan su total (histórico de versiones que no descontaban el ajuste), se exige regularizarlas antes de registrar más devoluciones.
- El formulario de devoluciones consulta `POST /facturacion/devoluciones/previsualizar` al cambiar las cantidades: muestra el total de la NC y el saldo a favor que generará, y sugiere ese crédito exacto como monto del reembolso (antes proponía el total de la nota y el servidor lo rechazaba).
- **Despliegue:** en `backend`, ejecutar `python -m alembic upgrade head` (la base debe quedar en `0036`). Verificado con 42 pruebas unitarias, `smoke_operations.py` (incluye IGTF incluido en el pago USD, pagos no representables, redondeo a cero, pasos históricos y transición de devoluciones antiguas) y navegador Chromium a 1280/375 px (12 comprobaciones).

**Mayor y detal**
- Cada producto tiene precio al detal y precio al mayor.
- Cada cliente tiene una lista de precios.
- Cada almacén es "al mayor" o "al detal". Hay traslados entre almacenes (`POST /almacen/traslados`).
- Los almacenes existentes quedaron "al mayor". Hay que marcar cuál es el de detal.

**Clientes** (`/facturacion/clientes`)
- Lista con búsqueda y filtros: activos, con saldo, con deuda vencida, inactivos.
- Ficha de cada cliente: datos, contacto, saldo, vencido, crédito disponible, notas por cobrar y todos sus documentos.
- Condiciones de crédito: límite en USD (vacío = sin tope) y días de crédito.
  - Una nota a crédito sin fecha de vencimiento vence a los días de crédito del cliente.
  - Una nota a crédito no se confirma si el saldo del cliente más la nota pasa del límite.
  - La venta rápida no revisa el límite, porque se cobra en el acto.
- Al facturar, debajo del cliente se ve lo que debe y su crédito disponible.

**Primeros pasos**
- Lista guiada para una empresa nueva, arriba de Venta rápida, Cotizaciones y Migración inicial: almacenes, productos, tasa BCV y primera venta (clientes, saldos y financiadora son opcionales).
- Desaparece sola cuando lo necesario está hecho, y se puede ocultar.

**Migración inicial** (`/migracion`)
- Pensada para traer los datos de Treinta u otro sistema. Tres pasos: productos con existencia, clientes y saldos por cobrar.
- Lee las columnas por nombre, con sinónimos, en cualquier orden; el encabezado puede estar en las primeras 10 filas.
- Productos sin código reciben un SKU a partir del nombre. Volver a subir el archivo actualiza y deja la existencia igual a la del archivo.
- Cada saldo por cobrar queda como una nota de entrega a crédito confirmada, sin mover inventario, con el producto técnico `SALDO-INICIAL`. Subir el mismo archivo otra vez no duplica.
- Saldos en Bs se pasan a USD con la tasa BCV de la fecha.
- Hay plantillas descargables para cada paso.
- No se ha probado con un archivo real exportado de Treinta: las columnas se adivinaron. Ajustar los sinónimos en `backend/app/services/migration.py` cuando haya uno.

**Compras y proveedores** (`/compras`)
- Requiere permiso de márgenes (el costo de compra es dato sensible).
- Catálogo de proveedores con RIF, contacto, días de crédito y desactivación. El nombre no se puede repetir aunque cambien mayúsculas o acentos.
- Compra a proveedor (`COM-00001`): borrador → confirmada / anulada. Al confirmarse sube la existencia del almacén y deja la deuda (si es a crédito) o registra el pago de contado enlazado. Admite compras bonificadas (total 0) sin generar pago.
- Cuentas por pagar: antigüedad por proveedor, pagos en USD o VES con abono automático (primero la que vence antes) o manual, anticipos a favor, edición dentro de 72 h, anulación y estado de cuenta con Imprimir/PDF/Excel (en partes de 500 movimientos si el tramo es mayor).
- Altas de pagos y aplicaciones de anticipos son idempotentes (`attempt_id`): un reintento tras perder la respuesta no duplica abonos.
- La opción «Ingreso manual» de Almacén queda para devoluciones de clientes o ajustes; la entrada normal de mercancía es por Compras.

**Valuación de inventario** (`/configuracion`)
- La dirección elige por empresa: Promedio ponderado (por defecto), FIFO o LIFO.
- El cambio aplica desde ese momento: la existencia actual queda como capa base a su costo promedio. Las ventas en FIFO/LIFO consumen capas (`inventory_layers`) y guardan el costo efectivo por línea; al anular una venta se reponen las capas. En FIFO/LIFO el costo del producto no se edita a mano.

**Devoluciones** (`/facturacion/entregas` → botón «Devoluciones»)
- Devolución parcial o total de una nota de entrega confirmada (`NC-00001`), validando que nunca se devuelva más de lo entregado menos lo ya devuelto. Redondeo acumulativo: las parciales suman exactamente el total de la nota; se admiten líneas bonificadas ($0).
- Repone la existencia del almacén: en promedio entra al costo vigente; en FIFO/LIFO crea capa vinculada a la devolución (si ya se consumió, no se puede anular). IGTF prorrateado acumulativo.
- Idempotente con `attempt_id` (también al aplicar crédito). Anular la NC revierte inventario y saldo; no se puede anular la nota original ni el cobro que respalda un saldo a favor ya usado, ni la nota receptora con crédito aplicado.
- Si la nota ya estaba pagada, la devolución genera saldo a favor: se reembolsa en caja (salida en Tesorería; requiere módulo Finanzas con márgenes) o se aplica a otras notas abiertas del mismo cliente.
- Fuera de alcance por ahora: saldos iniciales migrados (`SALDO-INICIAL`) y ventas financiadas no admiten devolución directa.

**Comisiones** (`/comisiones`, requiere permiso de márgenes)
- «Tabulador»: crea y edita escalas por vendedor con fecha de vigencia. El margen exacto de cada línea elige el porcentaje aplicado a su venta neta, sin IVA ni IGTF. Un tabulador con ventas calculadas queda protegido: para cambiarlo se crea otra vigencia.
- «Cálculo»: resumen por vendedor y detalle por producto/documento. El margen usa la precisión almacenada y los centavos se reparten para cuadrar con el subtotal de la nota.
- Ventas y devoluciones guardan margen, tasa, venta neta, utilidad y comisión. Las devoluciones reversan en su fecha; anular ventas o devoluciones agrega un contra-movimiento con fecha de anulación sin borrar el movimiento anterior.
- El vendedor se asigna en Facturación y Venta rápida. Los reintentos de caja conservan el vendedor original y no duplican la venta si cambia su grafía.

**Cuentas por cobrar** (`/cobranzas`)
- Notas por cobrar con "Aplicar cobro": usa un cobro existente o registra uno nuevo.
- Cobros con comprobante, banco y edición.
- Antigüedad de saldos.
- Estado de cuenta con impresión, PDF y Excel.

**Caja, bancos y gastos** (`/finanzas/caja-bancos`)
- Cuentas de caja (USD y Bs) y una por banco, con saldo. El saldo = saldo inicial + cobros − pagos − gastos, en la moneda de la cuenta; no hay tabla de movimientos que se pueda desincronizar: los movimientos se derivan de las filas.
- Los cobros y pagos a proveedores se registran solos en su cuenta: si no se indica, se elige la única caja de la moneda (sin banco) o el banco por nombre; con varias opciones posibles quedan sin asignar, nunca adivina.
- Gastos sencillos desde cualquier cuenta, con categoría y descripción; edición dentro de 72 h y anulación.
- Cierre de caja diario por caja de efectivo: saldo esperado contra efectivo contado, con diferencia; un reintento del mismo día devuelve el cierre hecho y los valores guardados (idempotente).
- Requiere módulo Finanzas con permiso de márgenes: los saldos son dato sensible, igual que Ventas financiadas.
- La inicial de una venta financiada y las cuotas cobradas en Bs entran a su cuenta (caja o banco nombrado) y cuentan en el cierre de caja. Un cobro de cuota en divisas (Efectivo USD o Zelle) no se imputa a ninguna cuenta.

**Ventas financiadas** (`/finanzas/ventas-financiadas`)
- Las cuotas son fijas en USD. El cliente las paga en Bs a la tasa BCV del día de pago, como funciona Cashea.
- Calendario: la inicial es la cuota 0 y las cuotas van cada 14 días, según la financiadora.
- Niveles por financiadora (pestaña Financiadoras): cada nivel tiene inicial mínima y cuotas posibles. «Usar niveles de Cashea» carga la tabla del Club Cashea (Semilla 60 % y 3 cuotas; Raíz 50 % y 3; Hoja a Araguaney 40 % y 3/6/9/12) como punto de partida editable, porque Cashea cambia sus condiciones con promociones.
- En cada venta (caja, nota de entrega financiada y registro manual) se elige el nivel; la inicial puede subirse (inicial flexible) y bajarse del mínimo solo confirmando que la financiadora la aprobó. La venta guarda nivel, inicial, cuotas y número de orden; cambiar la tabla después no altera ventas hechas.
- La caja y la facturación leen las financiadoras con `GET /facturacion/financiadoras`, sin comisión ni permiso de márgenes.
- Integración directa con Cashea: su API pública (docs.cashea.app) solo cubre el catálogo. La API de órdenes en tienda (QR, link, inicial, conciliación) la dan a integradores certificados (por ejemplo Altic con Odoo). Cuando se consiga, reemplaza la copia manual de nivel, inicial y cuotas sin cambiar el modelo de datos.
- Al marcar una cuota cobrada se registran fecha, forma de pago, banco y referencia. Si los Bs se dejan vacíos, se calculan como USD × tasa BCV del día.
- Cada venta muestra su estado: al día, atrasada (con cuotas vencidas) o saldada.
- Cada venta muestra también el saldo por cobrar en USD y la pérdida frente al dólar Binance.
- «Cuotas por cobrar»: todas las cuotas pendientes por vencimiento, filtro por financiadora y cobro de varias cuotas con un solo depósito.
- El cálculo de margen está en `margin()`, en `backend/app/services/financing.py`, y tiene una autoprueba.
  - Con cuotas en USD no hay pérdida contra el BCV.
  - La pérdida real es al cambiar los Bs al dólar Binance.
  - El Excel `Diferencial_Cambiario_Venta_Cashea_100USD.xlsx` supone cuotas fijas en Bs. Si al marcar cada cuota se escriben esos Bs (17.785,11), el sistema reproduce sus cifras al céntimo (margen BCV 27,02, Binance 11,68, pérdida 18,32); la autoprueba lo comprueba.
  - Un cobro en divisas (Efectivo USD o Zelle, o la inicial en USD en caja) no tiene pérdida contra Binance: no hubo Bs que cambiar.
  - Costo y comisión se reparten por cuota según su parte del precio: la última fila de la tabla y el resumen dan el mismo margen.
  - Si un cobro no tiene tasa Binance (de ese día o hasta 4 días antes), la pérdida mostrada es la de los demás cobros y el margen acumulado Binance se detiene en esa cuota.
- **Estado de cuenta de la venta financiada:** botón «Estado de cuenta» dentro del detalle de cada venta, con Imprimir, PDF y Excel (`POST /financiamiento/exportar`). Reutiliza `evaluate()`/`margin()` sin migraciones. Muestra principal cobrado a BCV, saldo pendiente en USD y su equivalente a la tasa BCV vigente, efectivo recibido en Bs (neto) y bruto en Bs sin duplicar cobros mixtos ni depósitos, comisión esperada vs. retenida estimada, diferencia de conciliación (`shortfall_usd`), pérdida acumulada vs. Binance (con advertencia si falta tasa), productos (desglose histórico real si cuadra con el principal o línea explícita de saldo de apertura) y calendario de cuotas con todas las partes del pago e IGTF separado. Si supera 496 filas, solo Excel se divide en partes numeradas; Imprimir y PDF conservan el documento completo. La URL `/finanzas/ventas-financiadas?venta=<id>` abre la venta directamente (también desde Facturación) y admite Atrás/Adelante.

### Estado de cuenta de la venta financiado

Trabajo realizado bajo `claudex-loop` (plan aprobado por Codex en la ronda 4, `builder=kimi`, más dos rondas de inspección de Codex con todos los hallazgos corregidos). Base `78160b9` y primer avance `2b26802`.

**Archivos principales:**

- `backend/app/services/document_excel.py`: constantes `MAX_EXPORT_BYTES` (1 MB), `MAX_EXPORT_ROWS` (500) y `MAX_CELL_CHARS` (500).
- `backend/app/api/financing.py`: dependencia `analysis_access` (bloquea Pulso en listado, detalle y exportación), campos extra en `GET /financiamiento/ventas/{id}` (`bcv_today`, `as_of`, `rate_source`, `commission_pct`, `collected_usd_bcv`, `shortfall_usd`, `binance_complete`, `igtf_usd`, `gross_bs_total`, `net_bs_received`, `products` con recuperación de líneas históricas, `payments` por cuota normalizados para cuotas pre-0029 e iniciales mixtas en cualquier orden) y `POST /financiamiento/exportar`.
- `frontend/src/app/api/[...path]/route.ts`: límite de stream de 1 MB aplicado también a `financiamiento/exportar`.
- `frontend/src/app/(client)/finanzas/ventas-financiadas/statement.ts` y `statement-card.tsx`: `prepareFinancedStatement()` memorizado con documento completo para Imprimir/PDF y partes para Excel, más `FinancedStatementCard` con los mismos datos en pantalla.
- `frontend/src/app/(client)/finanzas/ventas-financiadas/financed.tsx`: botón «Estado de cuenta», carga del detalle independiente del listado de 90 días, validación de UUID + `data.id === id`, URL `?venta=` con `popstate`, y «Reintentar» / «Volver al listado» en error.
- `frontend/src/lib/printable.ts`: corte de identificadores largos en bloques/celdas y cabecera PDF con ajuste de razón social.
- `frontend/src/app/(client)/facturacion/billing.tsx`: enlace «Ver venta financiada» apunta a `?venta=${doc.financed_sale_id}`.
- `backend/scripts/smoke_financing.py`: pruebas de exportación, iniciales mixtas USD→VES y VES→USD con IGTF, depósito con retención, cuotas pre-0029, históricos en USD/VES con sobrante y desglose de 3.000 × (1/30) USD. Reutiliza usuarios `finanzas-*@demo.kortex.invalid` con contraseña aleatoria guardada fuera del repo (en la PC anterior se borraron de la BD local 8 usuarios huérfanos `*@prueba.invalid` de pruebas viejas).

**Verificación completada en local (17/12/2026):**

- `npx tsc --noEmit -p .` y `npm run build -- --webpack` → OK.
- 40 pruebas unitarias (`test_plans`, `test_agent_usage`, `test_sync_scheduler`, `test_history`, `test_operation_reports`, `test_agent_operations`) → OK.
- 12 comprobaciones del constructor real `statement.ts` (venta pequeña en 1 documento, >500 filas sin pérdida ni duplicados, sin tasa Binance, sobrante) → OK.
- `PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe scripts/smoke_financing.py` → «Todo bien.» (en Windows hace falta `PYTHONIOENCODING=utf-8` por la flecha `→` en cp1252).
- Navegador Chromium a 1280 px y 375 px (15 comprobaciones): enlace `?venta=`, impresión vía iframe, descarga real de PDF y Excel con ambas secciones en un solo archivo, cambio A→B, Atrás/Adelante, ID inexistente, fallo de red con «Reintentar», rechazo de ID con `../` y ausencia de desborde horizontal en móvil.

**Pendiente:** commit y push de las correcciones de las dos rondas de inspección de Codex (con autorización del usuario).

### Validación local del 17/12/2026

Ejecutada bajo `claudex-loop` (plan aprobado en 3 rondas) sobre PostgreSQL local, API en `:8000`, portal cliente en `:3000` (`KORTEX_SURFACE=client`) y consola admin en `:3001` (`KORTEX_SURFACE=admin`) con Chromium headless.

- **Pulso (11/11 comprobaciones):** alta de empresas Pulso con y sin complemento de financiación desde `/superadmin/tenants`; límites efectivos de 3 usuarios y 1 almacén en `/billing/subscription`; proveedores y cuotas operativos, pero listado, detalle y exportación del análisis financiero bloqueados con el 403 específico de Brújula; valuación FIFO/LIFO rechazada (403) en API y deshabilitada en pantalla; rechazo de gerentes/vendedores en Pulso; creación real de un segundo administrador desde `/equipo` e inicio de sesión con acceso completo.
- **Selector de fuente y migración v1 en TechCore (14/14 comprobaciones):** en una empresa ERP no-demo, descarga de plantillas v1, carga de ventas en USD (con descuento e impuesto) y VES (con tasa BCV) más una venta financiada con cuotas y liquidación conciliada; vista previa sin errores, confirmación de ambos lotes, re-carga idempotente (`0 nuevos`), reporte «Ventas por origen» con el neto exacto esperado ($399,58 USD sin doble conteo de la financiación), cambio del selector del encabezado a «KÓRTEX ERP e históricos», reversión de `financiadas` y luego `historicas` desde la interfaz, desaparición de los datos importados, fuente externa intacta y corte editable de nuevo. Se conservó la financiadora «ValidacionLocal» como fixture reutilizable.
- **Agente IA real con OpenAI (`gpt-4.1-mini`):** consulta desde `/agente` con fuente Operación antes de revertir; respuesta real con el importe exacto ($399,58 USD) y tabla por origen, incrementando 1 el consumo mensual. Durante la validación se encontraron y corrigieron dos defectos en el agente:
  1. `validated_select` (`backend/app/ai_agent/tools.py`) rechazaba el `;` final que el modelo suele añadir al `SELECT`, agotando los reintentos y devolviendo «No hay datos suficientes». Ahora admite un único `;` al final sin permitir múltiples sentencias.
  2. `ChatResponse` (`backend/app/ai_agent/analyst.py`) devolvía 502 si el modelo usaba la clave `answer` en vez de `markdown`; ahora normaliza ese alias (con `explanation` y `recommendations`).
- **Costos en OpenAI:** `GET /v1/organization/costs?start_time=...` devuelve 403 (`Missing scopes: api.usage.read`); el tope mensual debe revisarse en el dashboard web de OpenAI.
- **Regresión:** `npx tsc --noEmit -p .`, `npm run build -- --webpack` y 42 pruebas unitarias (`36` únicas en los 6 módulos + reimportadas) en verde.

**Productos y almacén** (`/almacen`)
- Productos, existencias por almacén y movimientos.
- Ingreso (compra, recalcula el costo promedio), egreso (consumo, merma, daño) y ajuste por conteo (+ o −).
- Existencia mínima por producto: aviso de productos por reponer y filtros (por reponer, sin existencia, inactivos).
- Conteo físico: «Cargar por Excel» descarga el inventario actual; se corrige lo contado y al subirlo se ajusta solo la diferencia.
  Usa el mismo lector que la migración inicial.
- Traslados entre almacenes. Ninguna salida deja existencia negativa.
- Importación por Excel.

### Recorrido guiado
- Cada pantalla del panel tiene un recorrido paso a paso: se abre solo la primera vez que el usuario entra (se recuerda por usuario y pantalla en el navegador) y se repite con «¿Cómo funciona?» en el encabezado.
- Motor en `frontend/src/components/tour/guided-tour.tsx`; textos en `tour/steps/` (análisis, facturación, almacén y compras, finanzas). 38 pantallas.
- Cada paso apunta a un elemento por su texto visible o por selector; si el elemento no está (sin datos, otro rol), el paso se muestra centrado. Al cambiar el texto de un botón o título, actualizar el paso.

## Migraciones recientes

| Migración | Qué agrega |
|---|---|
| 0014 | Cobros: banco, comprobante |
| 0015 | Precio al mayor y lista de precios del cliente |
| 0016 | Canal del almacén: mayor o detal |
| 0017 | Forma de pago, banco y referencia de cada cuota financiada |
| 0018 | Monto en USD de cada cuota. Las cuotas existentes se convierten con la tasa del día de la venta |
| 0019 | Ficha de cliente: contacto, límite y días de crédito, notas y estado activo |
| 0020 | Existencia mínima por producto |
| 0021 | Vínculo fijo del cobro automático con su nota, referencia de los saldos iniciales e identificador de intento de la venta rápida |
| 0022 | Proveedores, compras, pagos a proveedores, método de valuación por empresa, capas de costo y vínculo de movimientos y líneas de origen |
| 0023 | Tesorería: cuentas de caja y bancos, gastos, cierres de caja y vínculo de cobros y pagos con su cuenta |
| 0024 | Devoluciones: notas de crédito parciales (`returns`, `return_lines`) y crédito aplicado a otras notas (`return_allocations`) |
| 0025 | Comisiones: tabuladores por vendedor, fecha de vigencia y tramos de margen |
| 0026 | Instantáneas de margen/comisión por línea y fechas de anulación para conservar los movimientos por período |
| 0027 | Primera confirmación, fecha/hora de anulación y tabulador aplicado; recuperación histórica desde movimientos de inventario |
| 0028 | Orden real de anulación de NC y montos derivados de comisión sin precisión fija |
| 0029 | Niveles por financiadora, condiciones de la venta financiada (nivel, número de orden, condiciones en la nota) y moneda, monto y cuenta de cada cuota cobrada |
| 0030 | Esquema para depósitos, detalle histórico de cuotas, partes de la inicial y base del IGTF |
| 0031 | Nombres de cuentas de Tesorería de hasta 80 caracteres, el largo del banco en cada cobro. Los nombres más largos se recortan sin repetirse |
| 0032 | Producto por empresa y usuarios contratados de Estratega. Las empresas anteriores quedan en ERP, con al menos tantos cupos como usuarios existentes en Estratega. |
| 0033 | Complementos por empresa, canal único y conservación del doble canal existente sin recargo. |
| 0034 | Consultas del agente y paquetes de IA de Estratega. |
| 0035 | Lotes de apertura, ventas históricas, base de comisión y tasas de cobros históricos. |
| 0036 | Ajuste firmado de redondeo de efectivo (`cash_rounding`, `cash_rounding_bs`, `cash_rounding_step`) en notas de entrega. |

En el servidor no hay que hacer nada a mano: en Coolify, el servicio `api` ejecuta `alembic upgrade head` antes de arrancar en cada despliegue.

## Siguiente trabajo

### Lo próximo, en orden (16/12/2026)

1. ~~Integrar el agente y los resúmenes con las fuentes de Análisis.~~ — hecho en local: `ai_agent/tools.py` consulta las relaciones de Operación + históricos con las mismas máscaras y permisos; el selector «KÓRTEX ERP e históricos» del encabezado envía `source="operations"` al agente; los resúmenes de n8n y las alertas (incluida una pasada diaria para empresas sin conector) usan `Analytics.for_report` y `Customers.for_report`. Verificado con `scripts/test_agent_operations.py` (esquema temporal, OpenAI y webhooks simulados).
2. Validar migraciones, reportes y permisos con archivos reales y en navegador. Revisar el presupuesto de OpenAI y los turnos de sincronización al desplegar.
3. Continuar con Fiscal. El [registro de pendientes](PENDIENTES.md#orden-de-trabajo) detalla las comprobaciones.

### Fase 0 · Consolidación de caja y financiación

Se validaron en una base aislada con migraciones hasta 0029 las seis pruebas integrales, las 14 autopruebas de servicios y TypeScript. Para repetir Compras, el proceso del script necesita la misma `DATABASE_URL` que la API porque verifica directamente las capas FIFO y la ventana de edición de pagos.

La caja valida moneda y tasa, conserva los datos del pago para reintentos y reconoce condiciones anteriores sin `tender`. Las cuotas en USD buscan la cuenta de su moneda. Si la empresa carece de cuentas activas en esa moneda se conserva la modalidad sin Tesorería. El cambio aplica al registrar cobros nuevos. Los cobros históricos sin cuenta requieren conciliación.

### Depósitos de financiadora y pago mixto (antes de Reportes)

Las 11 tareas del plan están hechas. Se verificó el ciclo 0029 → 0030 → 0029 → 0030 en una base de prueba con 31 cuotas y 73 documentos.

- **Depósitos (`/api/depositos`):** en Cobros, «＋ Depósito de financiadora» marca las cuotas que cubre una transferencia de Cashea. La vista previa muestra el bruto esperado a la tasa BCV, la retención estimada y la comisión configurada, y avisa si la retención supera la comisión en más de 2 puntos. El depósito recibe un número `LIQ-`, entra como un solo ingreso en Caja y bancos y se puede anular con motivo. Al anularlo, las cuotas vuelven a estar por cobrar. Un usuario sin permiso de márgenes no ve bruto, retención ni comisión.
- **Margen con la comisión real:** el margen de la venta financiada usa lo que la financiadora retuvo en los depósitos, no solo la comisión configurada.
- **Venta rápida con varias formas de pago:** hasta seis pagos por venta o por inicial, cada uno en su moneda y su cuenta. La última forma se llena sola con lo que falta. El IGTF (3 %) es opcional, solo sobre la parte en USD, y queda guardado en `igtf_base` de la nota. Se acepta una diferencia de 1 céntimo por redondeo en Bs.
- **Demo:** depósitos semanales de muestra de Cashea y Krece, con unas cuotas vencidas sin depositar.

Después del commit `d4210bb` se cerraron los hallazgos pendientes de la tercera ronda de Codex y de tres rondas más, que ya encontraban solo casos límite. Lo corregido:

- la caja envía el total que vio el cajero y el servidor lo compara;
- la caja calcula los totales con enteros exactos, igual que el servidor;
- los reintentos comparan el cliente, la tasa y el total;
- el nivel y las cuotas se validan contra la financiadora al guardar y al confirmar;
- los productos desactivados no se venden;
- los importes fuera de rango dan 422 y no 500;
- la caja borra la venta pendiente solo si es del mismo intento, aunque haya dos pestañas abiertas;
- la migración 0031 limita los nombres de cuenta a 80 caracteres.

Las rondas se cerraron por decisión del usuario.

Verificado el 15 dic. 2026: los seis smokes, las autopruebas y TypeScript pasan. En el navegador se registró y anuló un depósito desde Cobros y se revisó la caja con tres formas de pago a 375 px, sin desborde.

El cliente pide sobre todo dos cosas: saber cuánto pierde por vender financiado y cuadrar los cobros con Cashea. Por eso esto va antes que Reportes y Fiscal.

- **Diseño aprobado:** [superpowers/specs/2026-12-14-depositos-financiadora-design.md](superpowers/specs/2026-12-14-depositos-financiadora-design.md). Tiene dos partes:
  1. el depósito semanal de Cashea ligado a sus cuotas, con la comisión real en el margen;
  2. la venta rápida con varias formas de pago, con el IGTF opcional y nunca automático.
- **Plan de trabajo:** [superpowers/plans/2026-12-15-depositos-financiadora-y-pago-mixto.md](superpowers/plans/2026-12-15-depositos-financiadora-y-pago-mixto.md). Son 11 tareas, con sus pruebas, en orden.
- **Cómo se ejecuta (decidido por el usuario):** una tarea a la vez con revisión por tarea. Usar la skill `superpowers:subagent-driven-development`: un agente implementa cada tarea, otro la revisa antes de pasar a la siguiente, y al final hay una revisión completa.
- **Usar las skills y los plugins para agilizar el trabajo.** Están instalados en Claude Code. No hacerlo todo a mano:
  - `superpowers:subagent-driven-development` para ejecutar el plan; `superpowers:systematic-debugging` cuando algo falle; `superpowers:verification-before-completion` antes de dar una tarea por terminada;
  - el plugin de Codex (`/codex:review`, `/codex:adversarial-review` o `/codex:rescue`) para una segunda revisión de la lógica de montos, comisiones e IGTF;
  - `impeccable` para revisar las pantallas nuevas (Cobros, depósitos y venta rápida) en teléfono y escritorio;
  - el navegador integrado de Claude para probar en pantalla, con la API en 8001 y el frontend en 3000. El `.claude/launch.json` de los previews no se sube al repo: hay que crearlo en la otra PC;
  - `code-review` sobre el diff antes de cada commit grande.
- **Supuestos que el cliente debe confirmar:** ver «Preguntas para el cliente sobre Cashea» más abajo. Si contesta distinto, se ajusta la regla del bruto y de la comisión del diseño, no la estructura.
- **Pendiente aparte:** en el servidor, la demo solo muestra una venta financiada porque allá casi no hay tasas BCV históricas. Cargar el histórico de tasas o generar las ventas demo solo en días con tasa.

Pospuesto: el **módulo de Caja** para el punto de venta, con turnos, arqueo y un cajero que solo ve la caja. Quedó conversado: el turno empieza en cero, al cerrar se entrega lo contado a una cuenta de Caja y bancos, y en Finanzas falta un «traslado entre cuentas». Falta definir cómo se maneja el sencillo para el vuelto al abrir.

### Orden general de los módulos

Los módulos existentes de Operación se dan por cerrados tras la revisión independiente. Orden acordado para los módulos que faltan, buscando lo necesario y flujos simples:

1. ~~Compras y proveedores (cuentas por pagar)~~ — hecho (incluye método de valuación FIFO/LIFO/Promedio por empresa).
2. ~~Caja, bancos y gastos~~ — hecho (migración 0023, incluye auto-registro de cobros y pagos en su cuenta y cierre de caja diario).
3. ~~Devoluciones~~ — hecho (migración 0024: devolución parcial o total desde la nota de entrega confirmada, con reposición de inventario, IGTF prorrateado, reembolso en caja o saldo a favor aplicable a otras notas del cliente, y anulación de la NC).
4. ~~Comisiones por vendedor~~ — hecho (migraciones 0025–0028: tabulador por vigencias, margen exacto, instantáneas, devoluciones y anulaciones, recuperación de intentos de Venta rápida). Cuatro rondas de Codex; la última dejó solo hallazgos de bases con datos antiguos, anotados abajo.
5. **Migración de ventas históricas y financiadas** con plantillas propias antes de reportes.
6. **Reportes básicos con los datos propios:** ventas y utilidad del período, inventario valorizado, cuentas por cobrar y por pagar, flujo de caja. Implementados en Análisis para KÓRTEX ERP. Pendiente validación con archivos reales.
7. **Fiscal:** factura fiscal (impresora fiscal o imprenta digital SENIAT), libros de compra y venta, retenciones. Las notas de entrega actuales no tienen validez fiscal.

Fuera de alcance por ahora: contabilidad completa (plan de cuentas y asientos).

Pendientes de Ventas financiadas y migración:

1. **Importador del reporte de Cashea.** Hace falta un Excel o reporte real del portal de comercios para conocer sus columnas. Lo que debe hacer:
   - marcar las cuotas pagadas sin duplicarlas;
   - registrar la liquidación y la comisión;
   - listar lo que no pudo relacionar.
2. **Modalidad Base o Exprés por financiadora.**
   - En Base, el cliente le paga al comercio.
   - En Exprés, Cashea liquida cada semana, descontando la comisión.
   - Mientras el cliente lo confirma (preguntas abajo), se asume que Cashea deposita una vez por semana, en una sola transferencia que cubre varias cuotas y ya trae descontada la comisión. Sobre eso se diseñan los depósitos de financiadora.
3. ~~**Estado de cuenta de la venta financiada,** con impresión, PDF y Excel.~~ — código subido a `main`; faltan la revisión visual final en navegador y la inspección de Codex. Ver [«En curso»](#en-curso-estado-de-cuenta-de-la-venta-financiado).
4. **Opcional:** cuotas fijas en Bs por financiadora, si alguna trabaja así.
5. **API de órdenes de Cashea.** Pedir a Cashea acceso como integrador (documentación de órdenes en tienda y sandbox) para crear la orden con QR desde la caja y recibir nivel, inicial y cuotas sin copiarlos.
6. ~~**Inicial en pago mixto**~~ — hecho con la venta rápida de varias formas de pago. Los depósitos de financiadora también están hechos (ver arriba). El importador del reporte de Cashea (punto 1) podrá crear esos depósitos.
7. **Probar la migración con un Excel real de Treinta** y ajustar los sinónimos de columnas.

Preguntas para el cliente sobre Cashea (próxima reunión):

1. ¿Cashea les paga cada cuota a medida que el cliente la paga, o les liquida la venta completa de una vez (Exprés)?
2. ¿Cada cuánto deposita (semanal, quincenal, por venta) y a qué cuenta: en Bs a un banco nacional o en USD?
3. ¿Cuánto descuenta y sobre qué? ¿Un % del total de la venta, de cada cuota o un monto fijo? ¿Hay otros cargos, como IVA sobre la comisión o retenciones?
4. ¿A qué tasa convierte las cuotas a Bs: la BCV del día en que pagó el cliente o la del día del depósito?
5. ¿El portal de comercios trae un reporte por depósito con el detalle de cuotas y clientes? Pedir un Excel o PDF de ejemplo con datos reales.
6. ¿Algún cliente paga su cuota directamente en la tienda en vez de pagarle a Cashea?

Pendientes de Análisis (anotados el 14/12/2026; van después de administración, finanzas y ventas financiadas):

1. **Separar bien mayor y detal.** Hoy cada reporte se puede filtrar por canal y hay una comparación entre ambos. Falta un análisis propio del detal:
   - días de la semana con más compras;
   - horas con más compras. Hoy las facturas del ERP se guardan solo con fecha: hay que traer la hora de Odoo y de la venta rápida;
   - quiénes compran: clientes nuevos y recurrentes, frecuencia y ticket promedio;
   - de dónde vienen: ciudad o zona del cliente. Hay que traerla del ERP o pedirla en la ficha del cliente.
   Además, cada canal debe distinguirse a simple vista, por ejemplo con un color propio para mayor y otro para detal en todo el análisis.
2. **Modelo de reposición de inventario.** Hoy «Sugerencias de reordenamiento» sugiere comprar hasta cubrir 30 días de venta al ritmo del período, y en Almacén hay una existencia mínima por producto. Falta:
   - tiempo de entrega por proveedor;
   - existencia de seguridad;
   - descontar lo ya pedido y no recibido;
   - temporada;
   - agrupar la sugerencia por proveedor para armar la orden de compra.

### Crítica de diseño de Administración y finanzas y Ventas financiadas (15/12/2026)

**Avance local del 15/12.** El planificador detecta Operación a partir de cuentas activas, documentos, compras o ventas financiadas. Dirección con permiso de márgenes puede alternar entre Operación (toda la empresa) y ERP (por razón social). La proyección suma saldos activos en USD y Bs a tasa BCV, notas por cobrar y cuotas netas de comisión prevista, y descuenta compras pendientes. Si falta la tasa para convertir fondos, el saldo queda sin calcular. El simulador del portal redirige a la proyección.

Caja y bancos pasó a Operación con acceso directo al cierre por caja. Cuotas muestra netos por financiadora y semana de vencimiento como aproximación a la liquidación. Se aclararon las comisiones, se avisó también de retenciones inferiores a las esperadas y se corrigió el error de cancelación en Proveedores. Se ajustaron el recorrido, la navegación entre espacios, los títulos, el contraste, los plurales y la confirmación para anular gastos.

Verificado con TypeScript y una base PostgreSQL temporal migrada a 0031. En Chromium a 375 y 1440 px se revisaron Proyección, Caja y bancos, Cuotas, Depósitos y Proveedores sin desborde de página. Se comprobó el cambio de fuente ERP/Operación, el cierre de USD 100 sin diferencia y las alertas de retención en ambos sentidos. Un depósito de Bs 864 a 50 Bs/USD bajó las cuotas de 27 a 26 y subió el saldo de USD 765,72 a USD 783,00. Se corrigieron el selector de fuente, las etiquetas en Bs y el desplazamiento al cierre móvil. Falta confirmar con el cliente el calendario real de liquidación.

**Hallazgos originales de la revisión**

Se revisaron Cuentas por cobrar, Compras, Comisiones, Caja y bancos, Proyección de caja, Ventas financiadas y la caja con Cashea. La revisión se hizo con datos limpios de una tienda de electrodomésticos, en una base local aparte (`kortex_audit`). Puntaje: **24/40 (aceptable)**.

- **Útil:** la lógica de Cashea y la doble moneda está hecha para una tienda venezolana. Destacan tres cosas:
  - el panel de condiciones en la caja;
  - la conciliación de depósitos a la tasa BCV;
  - la pérdida frente a Binance por venta y por producto.
- **Poco entendible:** la información está repartida en lugares donde nadie la busca, y la misma pregunta tiene respuestas distintas según la pantalla.

Prioritarios, en orden:

1. **[P0] Tres cifras de caja distintas.**
   - Proyección de caja (`finanzas/planificador`) usa los datos del ERP conectado (Análisis).
   - Caja y bancos usa los datos de Operación.
   - El «Simulador de caja» de Ventas financiadas reutiliza `CashSimulator` de la landing, con datos ficticios (`financed.tsx:77`).
   - Cuentas por cobrar muestra $0 vencido.

   Corrección: sacar el simulador ficticio del producto, y que Proyección de caja use los datos de Operación cuando la empresa trabaja con el sistema propio.
2. **[P1] El cierre de caja está escondido.** Solo aparece al abrir una tarjeta de cuenta, y Caja y bancos está en el espacio Análisis («Finanzas y Cartera»), no en Operación. Corrección: llevar Caja y bancos a Operación y poner «Cierre del día» como acción visible.
3. **[P1] No se ve lo que debe la financiadora.** Cuotas por cobrar lista clientes con «días de atraso», pero al cliente lo cobra Cashea. Corrección: agrupar las cuotas por financiadora y semana de depósito, con el total que se espera recibir y los depósitos que faltan.
4. **[P2] La comisión no cuadra a la vista.** Cashea figura con 4 % en Financiadoras y el depósito dice «Comisión configurada 8 %». Probablemente es el 4 % del total calculado solo sobre las cuotas, sin la inicial. «Comisión esperada» y «retenida» aparecen juntas sin explicación. Corrección: usar la misma base y explicar la diferencia en una línea.
5. **[P2] Error técnico en Proveedores.** «signal is aborted without reason» aparece al abrir la página. En `compras/suppliers.tsx:34` falta la guarda `controller.signal.aborted` que sí tienen las otras pantallas.

Menores:

- «VES» en Caja y bancos y «Bs» en el resto.
- Plurales mal («1 compra pendientes»).
- El aviso del depósito solo salta si la retención es de más, no si es de menos (`cobranzas/deposits.tsx:78-84`).
- «Anular» un gasto no pide confirmación (`finanzas/caja-bancos/treasury.tsx`).
- Cambiar entre Análisis y Operación lleva al inicio (`/dashboard`).
- La etiqueta «Atrasada» tiene poco contraste (rose-600 sobre red-50, 4,3:1; usar rose-700).
- En Caja y bancos el título pasa del h1 al h3 sin un h2.
- Hay tres nombres para cosas parecidas: «Cartera», «Cuentas por cobrar» y «Cuotas por cobrar».

Sin revisar: la caja en teléfono, la navegación solo con teclado y el formulario «Registrar venta financiada».

### Planes, complementos y precios nuevos (en curso)

La primera entrega local incluye catálogo por producto, selección en la consola, tarifas de suscripción e implementación, límite de usuarios de Estratega y precios base en la landing. Conectado tiene acceso a Análisis. El portal desglosa los complementos activos y el total mensual. Queda pendiente el cobro automático. El detalle completo está en [PRECIOS-Y-PLANES.md](PRECIOS-Y-PLANES.md); su sección 8 lista lo que falta construir.

- **KÓRTEX ERP** (Operación y Análisis): $105 y $210 al mes, y Estratega a $55 por usuario con mínimo de 8.
- **KÓRTEX Conectado** (solo Análisis sobre el ERP del cliente): $69, $139 y $249. Solo para Odoo y fuera de la landing.
- **Complementos:**
  - Ventas financiadas en Pulso: $45;
  - Mayor y detal: $30;
  - usuario extra: $8;
  - razón social extra: $25;
  - paquete de IA: $20 por cada 1,000 consultas.
- Las empresas existentes conservan Mayor y detal sin costo.

Avance por tarea

1. **Hecho.** Producto ERP o Conectado por empresa, catálogos y controles de acceso.
2. **Operación por plan.** Pulso mantiene las operaciones básicas. Comisiones y selección de FIFO o LIFO requieren Brújula o Estratega.
3. **Complementos por empresa.** La consola configura usuarios y razones sociales adicionales, financiación de Pulso ERP y doble canal. En Estratega también permite paquetes de IA.
4. **Canal único.** La consola permite elegir mayor o detal. Quienes ya usaban ambos canales conservan el doble canal sin recargo.
5. **Almacenes de Pulso.** Uno con canal único y dos con doble canal. Se valida el alta manual, la importación y la reducción de cupos.
6. **Ventas financiadas.** Pulso ERP con el complemento permite cuotas y depósitos. El análisis de margen y pérdida cambiaria requiere Brújula o Estratega. La migración conserva la operación de Pulso si tenía financiadoras configuradas. Revisar esos contratos antes de facturar porque la estimación incluye $45 mensuales.
7. **Roles en Pulso.** Solo se crean administradores, con aviso de acceso completo. Los gerentes y vendedores anteriores conservan su rol. Dirección puede ajustar sus permisos.
8. **Tope de consultas del agente IA.**
   - Brújula: 100 al mes para la empresa.
   - Estratega: el administrador elige desde la gestión del equipo qué usuarios tienen acceso. La empresa recibe 200 consultas al mes por cada usuario con acceso, sumadas para todos.
   - Máximo 100 por usuario al día.
   - Contar las consultas, avisar cuando falte poco y bloquear con un mensaje claro.
   - El paquete de IA suma 1,000 consultas al mes.

   Con 0034 se cuenta una pregunta respondida, incluso sin datos, sin guardar el texto. Los errores liberan el cupo. Las reservas abandonadas caducan en 15 minutos. El día y el mes siguen la hora de Caracas. El aviso aparece al 80 %. El dueño tiene acceso y puede habilitar gerentes desde Equipo. El cupo se recalcula al cambiar permisos o paquetes, conservando el consumo del mes.
9. **Errores 429 de OpenAI:** El agente indica que se reintente en un minuto. Falta configurar el presupuesto mensual en OpenAI.
10. **Implementado en local.** El backend revisa cada minuto las conexiones de Conectado. Pulso mantiene 24 h y Brújula 4 h entre intentos. Estratega usa turnos diarios de media hora desde las 07:00 hasta las 19:00 inclusive, más uno a las 03:00, hora de Caracas.
11. **Migración histórica y financiada.** Implementada en local. Pendiente validación con exportaciones reales. Ver [plantillas y criterios](PENDIENTES.md).
12. **Cotizador de implementación.** Implementado como simulación. La importación histórica se cotizará cuando esté disponible.
13. **Landing.** Precios e implementación actualizados. Complementos publicados. Faltan funciones «próximamente».
14. **Página `/suscripcion`:** plan y complementos activos disponibles. Incluye el uso mensual de IA.
15. **Funciones «próximamente» de Estratega:** consolidado de varias empresas, presupuesto contra lo real, metas por vendedor y por sucursal, y bitácora de cambios.
16. **Servidor:**
    - backup externo de Postgres desde Coolify a S3, con una prueba de restauración al mes;
    - `EXECUTIONS_DATA_PRUNE` de 7 días en n8n;
    - monitoreo de caídas, RAM y disco.
17. **Estratega ERP por usuario.** Tarifas y cupos aplicados en la consola y en la suscripción.
    - El límite de usuarios es el de usuarios pagados, con un mínimo de 8.
    - El complemento «Usuario extra» de $8 no aplica a Estratega.
    - El cotizador de setup cobra $1,250 hasta 10 usuarios y suma $50 por cada usuario por encima de 10.

El análisis del detal por hora y día y el modelo de reposición siguen en «Pendientes de Análisis».

## Detalles conocidos sin resolver

- Las 18 pantallas de Operación se revisaron en 375 px y 1280 px sin desbordes. Las líneas de documentos y de venta rápida se ven como tarjetas en el teléfono.
- Se revisaron los PDF de una nota de entrega y de un estado de cuenta: se ven bien. Las fechas del estado de cuenta usan el mismo formato que la pantalla.
- El conector Galac sigue bloqueado: hace falta una PC con permisos de administrador. Ver [PENDIENTES.md](PENDIENTES.md).

## Notas de trabajo

- Los archivos de página (`page.tsx`) solo pueden exportar por defecto. Los componentes compartidos van en archivos hermanos, como `billing.tsx`, `quick-sale.tsx`, `receivables.tsx` y `warehouse.tsx`.
- El frontend llama a la API a través del proxy de Next.js en `/api/[...path]`.
- No se suben al repo `.claude/`, `backend/.env`, `frontend/.impeccable/` ni `KORTEX-Presentacion-comercial.pdf`.

## Revisión independiente (diciembre 2026)

Codex revisó los módulos de Operación en siete rondas (25, 14, 14, 8, 8, 8 y 3 hallazgos), Tesorería en dos rondas (14 y 12 hallazgos) y Devoluciones en dos rondas (12 y 11 hallazgos), cada una en una sesión nueva de solo lectura. Lo corregido incluye:

- El proxy del portal del cliente bloqueaba en producción todas las rutas de Operación.
- Operaciones simultáneas: un bloqueo por empresa serializa inventario, documentos, cobros e importaciones.
- Un pedido se despacha por nota de salida o se entrega directo, nunca ambos.
- El cobro automático (contado o venta rápida) queda enlazado a su nota y se anula con ella.
- No se anula una venta financiada con cuotas cobradas sin deshacerlas antes.
- La venta rápida no se repite si se pierde la respuesta.

La séptima ronda (12 dic, commit posterior a `0e94056`) encontró y corrigió tres hallazgos en la idempotencia de la venta rápida: la caja conserva el intento ante un 409 (antes lo borraba y el siguiente envío duplicaba la venta), la comparación de líneas acepta el mismo producto con precios distintos y normaliza el precio a la escala de la columna (4 decimales), y la migración `0021` quedó corregida para las bases que aún no la ejecutan (no hay producción desplegada ni base que corrió la versión anterior).

Comisiones tuvo tres rondas (12, 10 y 10 hallazgos), cada una en una sesión nueva. Se corrigieron rutas de superficie, precisión/redondeo, instantáneas por línea, vigencias protegidas por ID, anulaciones con contra-movimientos, evidencia histórica, reconstrucción cronológica de NC, aislamiento de intentos por empresa y recuperación del cuerpo completo de una venta pendiente. Hasta `0027` pasaron los cinco smokes, las autopruebas, `next build`, la migración limpia y las pruebas de superficie client/admin. Después se aplicaron las correcciones de la tercera ronda y `0028`: backend y TypeScript compilan y la migración local quedó aplicada. La última repetición del smoke no superó el login por un timeout del proxy local; no es una regresión de negocio confirmada. El 14 de diciembre se repitieron los cinco smokes (todos pasan, Operación con 107 comprobaciones), las autopruebas de los 14 servicios, `tsc` y la migración limpia `0001→0028` con bajada y subida `0024↔0028` en una base vacía.

La cuarta ronda de Codex sobre Comisiones (`ea0f5e9..4945c52`) dejó 6 hallazgos:

- **Corregidos el 14 de diciembre (cierran Comisiones):**
  - COMM-01 (medio): al crear el primer tabulador retroactivo, la instantánea de una devolución ya registrada se recalcula con la parte de la venta en vez del subtotal oficial de la NC (ej.: dos líneas de $0,335 → NC de $0,34 queda en $0,33). Corregido: al agregar el tabulador a una NC ya registrada se conservan su venta neta y su utilidad; solo cambian tasa y comisión. `smoke_commissions.py` prueba el caso.
  - COMM-06 (alto): en Venta rápida, si se perdió la respuesta de una venta y al reintentar la sesión venció (401), la caja borra el intento pendiente; tras volver a entrar se puede cobrar dos veces. Corregido: la caja conserva el intento ante 401/403 (y cualquier error que no sea un rechazo del servidor: 400, 404 o 422) y avisa que hay que volver a entrar y reintentar el mismo carrito.
- **Solo afectan a una base con datos anteriores a `0025`–`0027` o a cajas con un intento pendiente de una versión vieja.** No hay producción desplegada ni base de cliente con esas versiones, así que quedan anotados y no bloquean: COMM-02 (ventas a crédito despachadas antes de `0027` sin fecha de confirmación o de anulación recuperable), COMM-03 (`0028` reescribe fechas de anulación de NC ya guardadas), COMM-04 (ventas sin instantánea tras subir desde `0025`), COMM-05 (la caja no lee la clave vieja `kortex-caja-intento`). Si algún día se migra una base con esos datos, revisarlos primero.

Decisiones que siguen vigentes:

- El bloqueo por empresa hace una operación a la vez por empresa; basta para una pyme.
- La página del BCV se lee sin verificar su certificado, porque su cadena está incompleta. Una tasa automática se rechaza si varía más de 25 %, si es inválida o si su fecha está a más de 4 días, y nunca sobrescribe una tasa guardada.
- Cuando no hay tasa BCV de la fecha exacta, se usa la publicada más cercana dentro de ±4 días: el BCV adelanta la «fecha valor» al siguiente día hábil, y esa es la tasa que rige fines de semana y feriados. La búsqueda mira hacia atrás primero y hacia adelante solo si no hay nada en esa fecha ni antes.

Revisión de Codex sobre Ventas financiadas (14 dic, `d540a4b` + correcciones): corregidos la pérdida falsa en cobros en USD, la comisión distinta entre filas y resumen, la pérdida en cero cuando falta una tasa Binance, la tasa Binance vieja sin límite y la fecha de cobro por defecto (ahora hoy). Quedan anotados:

- Un cobro con menos Bs de los debidos se cuenta como cuota cobrada; lo que faltó queda como pérdida («Faltó»), no como saldo por cobrar. Es lo que hace el Excel del cliente; confirmar con él.
- El margen esperado de la venta financiada incluye el IVA en el precio (en la nota de entrega no). Hay que separarlo.
- Falta el historial de reversos de cuotas individuales. La venta manual con cobros ahora exige deshacerlos antes de borrarla.
- El cobro en lote no acepta el monto real del depósito: usa USD × BCV de cada cuota.
