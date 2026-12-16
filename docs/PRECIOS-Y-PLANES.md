# Precios, planes y costos de KÓRTEX

Tarifas del 15 de diciembre de 2026. El catálogo base está implementado localmente. Ver el avance en la sección 8.

KÓRTEX se vende de dos formas:

- **KÓRTEX ERP**: el sistema administrativo propio (Operación) más los reportes (Análisis). Es el producto principal y el que se publica en la landing.
- **KÓRTEX Conectado**: solo los reportes, leyendo el ERP que el cliente ya tiene. No se publica en la landing. Se ofrece en la conversación de venta y, por ahora, solo a clientes de Odoo 17, porque es el único conector que funciona.

Todos los precios son en USD.

---

## 1. Planes de KÓRTEX ERP

| | **Pulso** | **Brújula** | **Estratega** |
|---|---|---|---|
| **Mensual** | $105 | $210 | $55 por usuario, con un mínimo de 8 usuarios ($440) |
| **Anual** (2 meses gratis) | $1,050 | $2,100 | $550 por usuario, con un mínimo de 8 usuarios ($4,400) |
| **Para quién** | Una tienda o un negocio | Tienda o comercio que vende con Cashea u otras financiadoras | Grupo de empresas, varias sucursales o un equipo grande |

Estratega se cobra por usuario porque es el plan de los equipos grandes: el precio crece junto con el cliente. El mínimo de 8 usuarios evita que salga más barato que Brújula. Por ejemplo, con 3 usuarios costaría $165, menos que los $210 de Brújula, y con la IA incluida.

| Usuarios en Estratega | 8 | 10 | 15 | 20 | 30 |
|---|---|---|---|---|---|
| Mensual | $440 | $550 | $825 | $1,100 | $1,650 |

### Qué incluye cada plan

| Área | Pulso | Brújula | Estratega |
|---|---|---|---|
| **Facturación** (cotización, pedido, nota de entrega) | Sí | Sí | Sí |
| **Venta rápida** con pago mixto | Sí | Sí | Sí |
| **Clientes** con límite y días de crédito | Sí | Sí | Sí |
| **Cuentas por cobrar** | Sí | Sí | Sí |
| **Compras, proveedores y cuentas por pagar** | Sí | Sí | Sí |
| **Devoluciones** | Sí | Sí | Sí |
| **Caja, bancos, gastos y cierre de caja** | Sí | Sí | Sí |
| **Almacenes** | 1 | Ilimitados, con traslados | Ilimitados, con traslados |
| **Ventas financiadas** (cuotas y depósitos de Cashea) | Complemento | Sí | Sí |
| **Comisiones por vendedor** | No | Sí | Sí |
| **Valuación FIFO o LIFO** (promedio en todos) | No | Sí | Sí |
| **Mayor y detal** | Complemento | Complemento | Incluido |
| **Consolidado de varias empresas** | No | No | Sí (próximamente) |

### Reportes

| Reporte | Pulso | Brújula | Estratega |
|---|---|---|---|
| Pulso Ejecutivo | Sí | Sí | Sí |
| Ventas | Sí | Sí | Sí |
| Cartera vencida | Sí | Sí | Sí |
| Inventario y rotación | No | Sí | Sí |
| Inteligencia de clientes | No | Sí | Sí |
| Capital de trabajo | No | Sí | Sí |
| Pérdida cambiaria y margen real por financiadora y producto | No | Sí | Sí |
| Caja a 30, 60 y 90 días con escenarios | No | Sí | Sí |
| Análisis del detal por hora, día y recurrencia | No | Sí (próximamente) | Sí (próximamente) |
| Comparación entre canales mayor y detal | Con complemento | Con complemento | Sí |
| Presupuesto contra lo real | No | No | Sí (próximamente) |
| Metas por vendedor y por sucursal | No | No | Sí (próximamente) |
| Reposición sugerida agrupada por proveedor | No | No | Sí (próximamente) |

### Alertas, IA, límites y soporte

| | Pulso | Brújula | Estratega |
|---|---|---|---|
| Alertas | No | Operativas, como quiebre de stock | + Anomalías: caída de margen y cliente inactivo |
| Resúmenes por correo | No | Semanal | Semanal y diario con IA |
| Agente IA | No | Prueba: 100 consultas al mes | 200 consultas al mes por cada usuario con acceso al agente, sumadas para toda la empresa, con tope de 100 por usuario al día |
| Razones sociales | 1 | 2 | 5 |
| Usuarios | 3 | 10 | Los que se paguen, desde 8 |
| Roles | Solo administrador | Por área y por vendedor | Por área y por vendedor |
| Bitácora de cambios | No | No | Sí (próximamente) |
| Soporte | Correo, respuesta en 48 h | WhatsApp en horario laboral, respuesta en 24 h | WhatsApp VIP, respuesta en 4 h, y 1 revisión mensual de resultados |

"Próximamente" significa que la función se anuncia pero todavía no existe. Se publica así para no prometer como hecho algo que no está construido.

### Quién usa el agente IA en Estratega

- El administrador de la empresa elige qué usuarios pueden usar el agente. Por ejemplo, el dueño y los gerentes, y no los cajeros.
- La empresa recibe 200 consultas al mes por cada usuario con acceso. Con 4 usuarios con acceso, son 800 consultas al mes para repartir entre ellos.
- Cada usuario tiene un tope de 100 consultas al día, para que uno solo no gaste el cupo de todos.
- Si la empresa necesita más, compra el paquete de 1,000 consultas o da acceso a más usuarios.
- Así el costo de la IA crece igual que lo que paga el cliente: cada usuario con acceso cuesta entre $2 y $4 de IA al mes como máximo, y paga $55.

### Por qué cada plan

- **Pulso** cubre la operación completa de una sola tienda. Tener un solo almacén empuja a Brújula a quien crece o separa mayor y detal.
- **Brújula** es el plan principal. Incluye todo lo de Cashea, operación y análisis, porque muchas tiendas que venden con Cashea no son tan grandes como para pagar Estratega.
- **Estratega** no es "más reportes". Es para dirigir varias empresas o un equipo grande con IA. Se sube a Estratega por tener más de 2 empresas o más de 10 usuarios, por el agente IA o por querer comparar sucursales y medir metas. Como se cobra por usuario, un grupo grande paga más que uno mediano.

---

## 2. Complementos

| Complemento | Mensual | Pulso | Brújula | Estratega |
|---|---|---|---|---|
| **Ventas financiadas** (solo operación: cuotas y depósitos, sin el análisis de pérdida cambiaria) | $45 | Disponible | Incluido | Incluido |
| **Mayor y detal**: dos precios por producto, listas de precios por cliente, almacenes por canal y comparación entre canales | $30 | Disponible, incluye un 2.º almacén | Disponible | Incluido |
| **Usuario extra** | $8 | Sí | Sí | No aplica: cada usuario cuesta $55 |
| **Razón social extra** | $25 | Sí | Sí | Sí |
| **Paquete de IA**: 1,000 consultas | $20 | No | No | Sí |

Sin el complemento Mayor y detal, cada empresa elige en el setup un solo canal, mayor o detal, y trabaja con un solo precio.

**Empresas existentes:** las que ya usan mayor y detal lo conservan sin costo.

---

## 3. Implementación de KÓRTEX ERP (pago único)

| | **Pulso** | **Brújula** | **Estratega** |
|---|---|---|---|
| **Precio** | **$350** | **$650** | **$1,250 hasta 10 usuarios**, y $50 por cada usuario adicional |
| Horas estimadas | 10 a 12 h | 20 a 25 h | 35 a 45 h |
| Configuración de la empresa: razones sociales, almacenes, cuentas de caja y bancos, tasas | Sí | Sí | Sí, para cada empresa |
| Migración de productos, existencias, clientes y saldos con la plantilla de Excel | Sí | Sí | Sí |
| Financiadoras y niveles de Cashea, tabulador de comisiones, roles | No | Sí | Sí |
| Capacitación | 2 sesiones | 4 sesiones | 6 sesiones, una por área |
| Acompañamiento después del arranque | 2 semanas | 1 mes | 1 mes y 1 revisión a los 60 días |

### Cómo se llegó al precio

- Con horas realistas, a $35 la hora: unos $400, $790 y $1,400.
- La regla general de ERP en la nube para pymes es cobrar entre 3 y 4 mensualidades: $315 a $420 en Pulso, $630 a $840 en Brújula y, con el mínimo de Estratega ($440 al mes), $1,320 a $1,760.
- En Pulso y Brújula, las dos referencias coinciden con la propuesta. En Estratega, los $1,250 quedan un poco por debajo de las dos referencias ($1,400 por horas y $1,320 por mensualidades). Es una decisión consciente, para no frenar la venta del plan alto. Si se quiere alinear con las referencias, el setup de Estratega debería subir a unos $1,400.
- Es una regla general, no un precio verificado del mercado venezolano.
- En Estratega, cada usuario por encima de 10 suma $50, porque cada uno necesita su usuario, su rol y su capacitación. Por ejemplo, con 15 usuarios el setup es $1,500.

### Extras

| Extra | Precio | Cuándo aplica |
|---|---|---|
| Limpieza de datos desordenados | $200 a $500 | Cuadernos, Excel sin formato o varios archivos, cuando la plantilla no alcanza |
| Importar el historial de ventas de 12 meses | $250 | Para que los reportes de rotación, recurrencia y caja sirvan desde el primer día. Todavía no existe |
| Configurar Mayor y detal | $75 | Cargar la segunda lista de precios y separar los almacenes |
| Configurar Cashea en Pulso | $75 | Financiadoras, niveles y primer depósito |
| Razón social adicional | $100 cada una | Por encima de lo que incluye el plan |
| Visita presencial | $80, más viáticos | Cuando la capacitación remota no basta |

### Formas de pago

- **50% al firmar y 50% al arrancar.** Protege el tiempo de implementación si el cliente se retira a mitad de camino.
- **Pago en 3 cuotas mensuales** junto con la mensualidad, para tiendas pequeñas. El total no cambia.
- **Plan anual: 50% de descuento en el setup.** Empuja el pago anual.
- **Cambio de plan:** quien sube de plan paga solo la diferencia de setup. Por ejemplo, de Pulso a Brújula son $300.
- **Clientes fundadores:** a los primeros 10 a 20 clientes se les puede regalar el setup a cambio de un testimonio o un caso de éxito.

---

## 4. KÓRTEX Conectado

### Mensualidad

| | **Pulso** | **Brújula** | **Estratega** |
|---|---|---|---|
| Mensual | $69 | $139 | $249 |
| Anual | $690 | $1,390 | $2,490 |
| Sincronización | Cada 24 h | Cada 4 h | Cada 30 min de 07:00 a 19:00 y una vez a las 03:00 (Caracas) |

Incluye los mismos reportes, alertas, IA, límites y soporte del plan equivalente de KÓRTEX ERP, pero sin la parte de Operación. La mensualidad es más baja porque el cliente sigue pagando su propio ERP.

La sincronización solo aplica a Conectado. En KÓRTEX ERP los datos se ven al instante en todos los planes.

### Implementación

| Tipo de ERP | Pulso | Brújula | Estratega | Disponible |
|---|---|---|---|---|
| Odoo 17 (nube o API) | $150 | $250 | $350 | Sí |
| Profit Plus o Galac (SQL Server local) | $280 | $380 | $480 | No: el conector de Profit es un esqueleto y el de Galac está bloqueado |
| Saint, SAP B1 o varias bases | $400 a $700 | | | No: no hay conector |

La fila "Sin sistema administrativo" de la tabla actual desaparece: ese cliente ahora es un cliente de KÓRTEX ERP.

---

## 5. Costos de infraestructura

### Cómo está montado hoy

Todo corre en un solo VPS, desplegado con Coolify (`compose.coolify.yaml`):

| Servicio | Qué es | RAM aproximada |
|---|---|---|
| Coolify y su proxy | Plataforma de despliegue | 0.8 a 1 GB |
| `postgres` | Postgres 17, la base de datos de todos los clientes | 0.5 a 2 GB, según los datos |
| `api` | Backend FastAPI | 0.3 a 0.6 GB |
| `client` | Portal de clientes, Next.js | 0.3 a 0.5 GB |
| `admin` | Consola de administración, Next.js | 0.3 a 0.5 GB |
| Landing | `compose.landing.yaml` | ~0.2 GB |
| n8n | Alertas y resúmenes por correo | 0.3 a 0.6 GB |
| **Total** | | **~3 a 5 GB** |

Las cifras de RAM son estimados, no mediciones. Hay que medir el consumo real en el servidor con `docker stats`.

### Costo fijo mensual

| Concepto | Pago | Al mes los primeros 24 meses | Al mes desde la renovación |
|---|---|---|---|
| VPS Hostinger KVM 2 (2 vCPU, 8 GB de RAM), servidor en EE. UU. | $172.61 por 24 meses, con el 20% de descuento por referido | $7.19 | $14.99 |
| Backup diario de Hostinger | $144 por 24 meses | $6.00 | $6.00 |
| Backup externo de la base de datos (Cloudflare R2 o Backblaze B2) | Según uso | $0 a $1 | $0 a $1 |
| Dominio | Gratis el primer año | $0 | ~$1 a $1.25 (verificar precio de renovación) |
| Correo de alertas y resúmenes | Vía n8n con una cuenta existente | $0 | $0 (con mucho volumen puede hacer falta un proveedor de correo transaccional) |
| **Total** | | **~$13 a $14** | **~$22 a $23** |

**Backups.** KÓRTEX ERP guarda la operación real de los clientes. Perder la base de datos ya no se arregla volviendo a sincronizar: es un riesgo legal y comercial. Por eso:

1. Contratar el backup diario de Hostinger.
2. Programar además un backup de Postgres fuera de Hostinger. Coolify permite programar backups de la base a almacenamiento compatible con S3.
3. Probar una restauración completa una vez al mes.

### Cuándo crecer el servidor

- Con el KVM 2 caben unos **15 a 30 clientes**, según cuánto los use cada uno. Es un estimado; hay que medirlo.
- Subir al KVM 4 o al KVM 8 cuando la RAM pase del 70% de forma sostenida o se llegue a unos 25 clientes. Hostinger permite subir de plan sin reinstalar.
- Con más de 50 clientes, mover n8n a su propio VPS.
- Con 100 clientes, la infraestructura costaría **entre $25 y $50 al mes**. No se verificaron los precios de los planes KVM más grandes.
- Configurar n8n para que borre las ejecuciones viejas (`EXECUTIONS_DATA_PRUNE`, con 7 días de retención). Si no, el historial llena el disco.

### Costo variable: OpenAI

La API key es de KÓRTEX, así que KÓRTEX paga todo el uso de la IA.

| Concepto | Costo estimado |
|---|---|
| Modelo | `gpt-4.1-mini`, con una tarifa supuesta de $0.40 por millón de tokens de entrada y $1.60 por millón de salida. Verificar la tarifa actual |
| Una pregunta al agente (hasta 6 rondas de herramientas) | $0.01 a $0.02 |
| Resumen diario con IA | Menos de $0.01 por resumen |
| Cliente Brújula (100 consultas al mes) | $1.50 a $2 al mes como máximo |
| Usuario de Estratega con acceso al agente (200 consultas al mes) | $1 a $2 en uso normal, $2 a $4 como máximo |
| Cliente Estratega con 8 usuarios, todos con acceso (1,600 consultas al mes) | $8 a $16 en uso normal, $16 a $32 como máximo |

**Riesgos de compartir una sola key:**

- Sin un tope de consultas, un solo cliente puede gastar más que todo el VPS. Por eso los topes de IA son obligatorios.
- OpenAI limita las solicitudes por minuto según el nivel de la cuenta. Si muchos clientes preguntan a la vez, pueden recibir errores 429. Hay que revisar el nivel de la cuenta y configurar un límite de gasto mensual en el panel de OpenAI.

---

## 6. Proyección con 50 clientes en 2027 (escenario base)

Supuestos:

- Mezcla: 12 Pulso, 28 Brújula y 10 Estratega. Son las mismas proporciones del escenario de 100 clientes.
- Todos en KÓRTEX ERP, con pago mensual y sin complementos ni extras.
- Cada cliente Estratega tiene el mínimo de 8 usuarios ($440 al mes), todos con acceso al agente. Es el caso conservador: con más usuarios, el ingreso sube.
- Los clientes entran parejo durante el año: unos 4 por mes, hasta llegar a 50 en diciembre.
- La mensualidad promedio por cliente es de $230.80 (la mezcla de $105, $210 y $440).

### Crecimiento durante el año

| Fin de trimestre | Clientes | Mensualidades de ese mes |
|---|---|---|
| Marzo | 12 | ~$2,770 |
| Junio | 25 | ~$5,770 |
| Septiembre | 38 | ~$8,770 |
| Diciembre | 50 | **~$11,540** |

Al cierre de 2027, las mensualidades suman unos **$138,500 al año** en régimen.

Si los clientes Estratega tienen 10 usuarios en promedio y no 8, las mensualidades de diciembre suben a unos $12,640.

### Ingresos de 2027

| Concepto | Monto |
|---|---|
| Mensualidades cobradas en el año. Como los clientes entran poco a poco, cada uno paga en promedio unos 6.5 meses: 50 × 6.5 × $230.80 | **~$75,000** |
| Implementaciones: 12 × $350 + 28 × $650 + 10 × $1,250 | **~$34,900** |
| **Total de 2027** | **~$109,900** |

Con descuentos en el setup (cuotas, plan anual al 50% o clientes fundadores gratis), el ingreso por setup baja. Si los primeros 10 clientes no pagan setup, son unos $7,000 menos.

### Costos técnicos

| Concepto | En diciembre, con 50 clientes | En todo 2027 |
|---|---|---|
| IA de Estratega (10 clientes con 8 usuarios con acceso) | $80 a $320 al mes | ~$500 a $1,900 |
| IA de prueba en Brújula (28 clientes) | $42 a $56 al mes | ~$250 a $340 |
| Servidor y backups | $20 a $40 al mes | ~$200 a $320 |
| **Total** | **~$140 a $420 al mes, entre el 1.2% y el 3.6% de las mensualidades** | **~$950 a $2,560** |

El costo del servidor en 2027 no incluye los $316.61 que ya se pagan por adelantado por 24 meses del KVM 2 con backup.

**Servidor:** el KVM 2 alcanza hasta unos 25 clientes. Hay que subir al KVM 4 o al KVM 8 a mitad de año, más o menos en junio. Con 50 clientes, n8n todavía puede seguir en el mismo VPS.

### Horas de implementación

12 × 11 h + 28 × 22.5 h + 10 × 40 h = **unas 1,160 horas en el año**, unas 22 horas por semana.

Eso equivale a una persona a medio tiempo dedicada solo a implementar, además del soporte. Los $34,900 del setup alcanzan para pagarla.

---

## 7. Proyección con 100 clientes en el primer año (escenario alto)

Mezcla supuesta: 25 Pulso, 55 Brújula y 20 Estratega con 8 usuarios cada uno, todos en KÓRTEX ERP y sin complementos.

### Ingresos

| Concepto | Monto |
|---|---|
| Mensualidades: 25 × $105 + 55 × $210 + 20 × $440 | **~$22,975 al mes** |
| Implementaciones: 25 × $350 + 55 × $650 + 20 × $1,250 | **~$69,500 en el año** |

### Costos técnicos mensuales

| Concepto | Al mes |
|---|---|
| IA de Estratega (20 clientes con 8 usuarios con acceso) | $160 a $640 |
| IA de prueba en Brújula (55 clientes) | $85 a $110 |
| VPS, backups y dominio | $25 a $50 |
| **Total** | **~$270 a $800, entre el 1.2% y el 3.5% de las mensualidades** |

### Horas de implementación

25 × 11 h + 55 × 22.5 h + 20 × 40 h = **unas 2,300 horas en el año**. Eso es más de una persona dedicada solo a implementar. Ese es el cuello de botella del primer año, no el servidor. El dinero del setup alcanza para pagarla.

### Lo que esta proyección no incluye

- Sueldos de soporte e implementación. El valor de la hora de soporte no está definido.
- Comisiones bancarias o de las plataformas de cobro.
- Impuestos.
- Ingresos de complementos y extras de setup.
- Clientes de KÓRTEX Conectado.

---

## 8. Avance de implementación

La migración 0032 incorpora producto y cupos. La consola permite seleccionar ambos, cotizar la implementación base y consultar el descuento anual de ERP. El portal muestra las tarifas del producto y la landing publica las de ERP. Conectado Estratega tiene precio fijo y cupos configurables desde ocho, según la interpretación de los límites equivalentes. La migración 0033 añade los complementos operativos. La suscripción muestra su desglose mensual. El cobro automático queda pendiente.

Lo que ya está anotado en `docs/ESTADO-ACTUAL.md` no se repite aquí: Reportes básicos con datos propios, Fiscal, el análisis del detal por hora y día, el modelo de reposición, el importador de Cashea y la migración desde Treinta.

### A. Planes y cobro (necesario para lanzar)

1. **Tipo de producto por empresa: ERP o Conectado.** Implementado con un catálogo por producto en `plans.py`.
2. **Operación por plan.** Pulso mantiene las operaciones básicas. Comisiones y selección de FIFO o LIFO requieren Brújula o Estratega.
3. **Complementos por empresa.** La consola configura usuarios y razones sociales adicionales, financiación de Pulso ERP y doble canal. En Estratega también permite paquetes de IA.
4. **Canal único.** La consola permite elegir mayor o detal. Quienes ya usaban ambos canales conservan el doble canal sin recargo.
5. **Almacenes de Pulso.** Uno con canal único y dos con doble canal. Se valida el alta manual, la importación y la reducción de cupos.
6. **Ventas financiadas.** Pulso ERP con el complemento permite cuotas y depósitos. El análisis de margen y pérdida cambiaria requiere Brújula o Estratega. La migración conserva la operación de Pulso si tenía financiadoras configuradas. Revisar esos contratos antes de facturar porque la estimación incluye $45 mensuales.
7. **Roles en Pulso.** Solo se crean administradores, con aviso de acceso completo. Los gerentes y vendedores anteriores conservan su rol. Dirección puede ajustar sus permisos.

### B. IA

8. **Tope de consultas del agente.**
   - Brújula: 100 consultas al mes para la empresa.
   - Estratega: el administrador elige qué usuarios tienen acceso al agente. La empresa recibe 200 consultas al mes por cada usuario con acceso, sumadas para todos.
   - En los dos planes, un máximo de 100 consultas por usuario al día.
   - El agente muestra el consumo, avisa al 80 % y bloquea nuevas consultas al llegar al tope. Cada paquete de Estratega suma 1.000 consultas al mes.

   Con 0034 se cuenta una pregunta respondida, incluso sin datos, sin guardar el texto. Los errores liberan el cupo. Las reservas abandonadas caducan en 15 minutos. El día y el mes siguen la hora de Caracas. El aviso aparece al 80 %. El dueño tiene acceso y puede habilitar gerentes desde Equipo. El cupo se recalcula al cambiar permisos o paquetes, conservando el consumo del mes.
9. **Estratega ERP por usuario** (cotización y límite implementados): $55 por usuario al mes, con un mínimo de 8. El límite de usuarios de Estratega pasa a ser los usuarios pagados, y no "ilimitados". El cotizador de setup suma $50 por cada usuario por encima de 10.
10. **Manejo de errores 429 de OpenAI.** El agente indica que se reintente en un minuto. Falta configurar el presupuesto mensual en OpenAI.

### C. KÓRTEX Conectado

11. **Implementado en local.** El backend revisa cada minuto las conexiones de Conectado. Pulso mantiene 24 h y Brújula 4 h entre intentos. Estratega usa turnos diarios de media hora desde las 07:00 hasta las 19:00 inclusive, más uno a las 03:00, hora de Caracas.

   El turno de cierre admite arranques hasta antes de las 19:05 y el nocturno hasta antes de las 03:30. El último intento registrado, incluso fallido, cubre el turno. No se acumulan turnos perdidos. Se requiere una primera sincronización manual exitosa y razones sociales seleccionadas. Soporte puede sincronizar manualmente a cualquier hora. Solo Odoo 17 admite sincronización automática.

### D. Funciones de Estratega anunciadas como "próximamente"

12. **Consolidado de varias empresas:** reportes que suman y comparan razones sociales y sucursales.
13. **Presupuesto contra lo real:** cargar un presupuesto mensual y compararlo con lo ejecutado.
14. **Metas por vendedor y por sucursal**, con avance en el mes.
15. **Bitácora de cambios:** quién creó, editó o anuló cada documento, cobro o pago, y cuándo.

### E. Implementación

16. **Migración histórica y financiada.** Se ejecuta como bloque propio después de planes y antes de reportes, con [plantillas de KÓRTEX](PENDIENTES.md).
17. **Cotizador de setup en la consola de administración** (`erp-setup-quote.tsx`): simula extras de ERP, cuotas y diferencia dentro del mismo producto. El descuento anual del 50 % se aplica a la diferencia base, sin extras. Los servicios opcionales no se guardan. Se excluye la migración histórica hasta disponer del importador.

### F. Landing y portal

18. **Landing.** Tarifas ERP, complementos e implementación publicados en la versión local. Falta identificar las funciones próximas.
19. **Página de suscripción del cliente** (`/suscripcion`): muestra el plan y los complementos activos. Incluye el consumo mensual de IA.

### G. Operación del servidor

20. **Backup externo programado** de Postgres desde Coolify a almacenamiento S3, y una prueba de restauración mensual.
21. **Retención de n8n:** `EXECUTIONS_DATA_PRUNE` con 7 días.
22. **Monitoreo:** aviso cuando el sitio se cae y cuando la RAM o el disco pasan del 70%.

### Pendiente de decidir

- Valor de la hora de soporte e implementación.
- Cómo se cobran las mensualidades: transferencia, Zelle o Binance, y qué pasa si un cliente no paga. `tenant.is_active` ya permite suspender una empresa.
- Si KÓRTEX Conectado vende Profit y Galac antes de que existan sus conectores.
