# Depósitos de financiadora (cuadre de cobros con Cashea)

Fecha: 14/12/2026. Estado: listo para aprobación (revisado por un lector independiente).

## Para qué

El cliente quiere dos cosas de Ventas financiadas:

1. Saber cuánto pierde por vender financiado.
2. Cuadrar lo que le paga Cashea.

Hoy los cobros de cuotas no se pueden cuadrar. Cada cuota se «marca cobrada» por separado: se guardan fecha, método y banco dentro de la cuota, sin un documento que represente el depósito. Ese cobro no aparece en Cuentas por cobrar → Cobros.

Cashea, según lo que asumimos (ver «Supuestos»), deposita una sola transferencia por semana. Esa transferencia cubre cuotas de muchos clientes y ya trae la comisión descontada. Sin un registro de ese depósito no hay nada contra qué comparar el reporte de Cashea ni el estado de cuenta del banco.

## Supuestos (por confirmar con el cliente)

Las preguntas están en `docs/ESTADO-ACTUAL.md`, «Preguntas para el cliente sobre Cashea».

- Cashea deposita una vez por semana, en Bs, a un banco nacional. Cada depósito cubre varias cuotas de varios clientes.
- El depósito ya viene neto: Cashea descuenta su comisión (y cualquier otro cargo) antes de transferir.
- Lo que Cashea debía por cada cuota es su monto en USD a la tasa BCV del día del depósito.

Si el cliente contesta distinto, cambia la regla del bruto (sección «Cálculo»), no la estructura.

## Metas

- Un documento nuevo, **Depósito de financiadora**, numerado por empresa (`LIQ-00001`). Guarda:
  - financiadora, fecha, cuenta bancaria donde entró, monto recibido en Bs, referencia y nota;
  - las cuotas que cubre.
- Se registra desde **Cuentas por cobrar → Cobros**, con un botón «Depósito de financiadora» junto a «Registrar cobro». También desde **Ventas financiadas → Cuotas por cobrar**, que hoy tiene «Cobrar con un depósito». Las dos entradas abren el mismo formulario.
- Al registrarlo, la pantalla muestra:
  - lo que se esperaba (bruto);
  - lo recibido;
  - la diferencia, en Bs y en % del bruto;
  - la comisión configurada en la financiadora, para comparar.
- El depósito entra a **Caja y bancos** como un solo ingreso por el monto recibido, igual al que aparece en el estado de cuenta del banco.
- **Anular** un depósito devuelve sus cuotas a «por cobrar». El depósito queda en el historial como anulado, igual que los recibos.
- **Pérdida real:** para las cuotas cobradas por depósito, la comisión que cuenta es la que Cashea retuvo de verdad, no el % configurado. La pérdida contra Binance se calcula sobre los Bs que entraron.
- **Lista de depósitos** en Cobros, en una pestaña o sección propia («Depósitos de financiadoras»), con su detalle: cuotas cubiertas, bruto, retenido y neto por cuota.
- **La demo** genera depósitos semanales de Cashea y Krece en lugar de cuotas cobradas una por una, para poder mostrar el cuadre.

## Fuera de alcance

- Importar el reporte de Cashea. Llega después y creará este mismo documento.
- Depósitos en USD (Zelle o cuenta en el exterior). Se agregan si el cliente contesta que así le pagan.
- Cobrar a Cashea como un «cliente» en los recibos normales (REC). Se descartó: los recibos alimentan el estado de cuenta, la antigüedad de cartera y las comisiones de vendedores, y habría que excluirlos en cada lugar.
- Contabilidad (asientos de comisión).

## Lo que no debe pasar

- Que una cuota quede cobrada dos veces, por dos depósitos o por depósito y marca individual.
- Que Caja y bancos cuente el dinero dos veces: el depósito y además cada cuota que cubre.
- Que una comisión retenida negativa (recibido mayor que el bruto) suba el margen sin aviso.
- Que se pierda el «marcar cobrada» individual. Sigue sirviendo para el cliente que paga su cuota en la tienda (pregunta 6 al cliente).

## Enfoques considerados

1. **Liquidación de financiadora (elegido).** Documento propio ligado a las cuotas; entra a Cobros y a Caja y bancos.
   - Elegido por el usuario el 14/12/2026.
   - Es lo que el futuro importador necesita crear.
   - No toca los recibos de clientes.
2. **Recibo normal de Cobros con Cashea como pagador.** Más unificado en apariencia, pero obliga a que el estado de cuenta, la antigüedad, las comisiones y los saldos a favor ignoren esos recibos. Es fácil que algo salga mal.
3. **Solo un botón en Cobros que marque cuotas.** No guarda el depósito, así que no hay nada que cuadrar. Descartado.

## Cómo funciona

### Datos (migración 0030)

Tabla nueva `financing_deposits`:

| Campo | Contenido |
|---|---|
| `id`, `tenant_id` | — |
| `provider_id` | Financiadora. |
| `number` | Correlativo por empresa, `LIQ-00001`. |
| `deposit_date` | Fecha del depósito. |
| `account_id` | Cuenta en Bs de Caja y bancos donde entró. |
| `amount_bs` | Monto recibido. |
| `bcv_rate` | Tasa BCV del día usada para el bruto. Se guarda para que el cálculo no cambie si luego se corrige la tasa. |
| `reference`, `notes` | — |
| `is_cancelled`, `cancelled_at`, `cancelled_by` | Anulado, cuándo y por quién. Los recibos hoy solo guardan `is_cancelled`; aquí se guardan también fecha y usuario. |
| `created_at`, `created_by` | — |

En `financed_installments`, dos columnas nuevas:

- `deposit_id`: depósito que la cubrió (nulo si se cobró sola o está por cobrar);
- `withheld_bs`: lo que la financiadora retuvo de esa cuota.

### Historial de cuotas y anulación

Al registrar el depósito se guarda una línea histórica por cuota en la misma transacción. Incluye identificadores originales, referencia, cliente, número de cuota, importe en USD, bruto en Bs, diferencia asignada y comisión esperada. La consulta del detalle usa estas líneas incluso después de anular el depósito o eliminar una venta manual.

La anulación exige motivo, usuario y fecha. Libera las cuotas para otro cobro y conserva el detalle original. Solo el depósito vigente afecta Tesorería. El historial respeta los mismos permisos de márgenes que el detalle activo.

Hasta confirmar el contrato y revisar una liquidación real, mostrar el descuento calculado como «Retención estimada». Una diferencia puede incluir otros cargos. Validar la tasa, las comisiones y las retenciones antes de presentarla como comisión real.

### Registrar un depósito

1. Se elige la financiadora. La lista muestra sus cuotas por cobrar, de la más vencida a la más lejana.
2. Se marcan las cuotas que cubre el depósito y se cargan fecha, cuenta, monto recibido y referencia.
3. Antes de guardar, la pantalla muestra bruto, recibido, diferencia (Bs y %) y la comisión configurada.
4. Al guardar, cada cuota queda cobrada:
   - `paid_date` = fecha del depósito;
   - `paid_bs` = bruto de la cuota;
   - `currency` = VES;
   - `payment_method` = «Depósito de financiadora»;
   - `deposit_id` y `withheld_bs` llenos;
   - `account_id` nulo, porque el dinero entra por el depósito.
5. Si alguna cuota ya se cobró mientras tanto, no se guarda nada y se avisa cuál (mismo bloqueo por empresa que usan hoy los cobros).
6. `paid_amount` = bruto en Bs, igual que un cobro individual en Bs.

Mientras una cuota esté en un depósito no anulado, no se puede deshacer su cobro individual ni borrar la venta. Primero se anula el depósito.

Las cuotas ya cobradas con el «Cobrar con un depósito» de hoy quedan como están: no se convierten en depósitos.

### Cálculo

- **Bruto de cada cuota** = monto USD × tasa BCV del día del depósito, redondeado al céntimo.
- **Bruto del depósito** = suma de los brutos.
- **Diferencia** = bruto − recibido. Se reparte entre las cuotas según su peso en USD. El céntimo que sobre va a la última, para que la suma cuadre exacto.
- **De dónde sale la comisión (decisión provisional, ligada a la pregunta 3 al cliente):** se asume que la financiadora cobra la comisión de toda la venta descontándola de sus depósitos.
  - Por eso la comisión configurada (`precio × %`) se reparte solo entre las cuotas 1..n según su peso en USD. La inicial (cuota 0), cobrada en tienda, lleva parte cero.
  - Esto cambia `margin()` también para las ventas sin depósitos. El total de la comisión esperada no cambia; solo cambia en qué cuotas cae.
- **Margen de la venta** (función `margin`): para una cuota con `withheld_bs`, su parte de comisión es `withheld_bs / bcv_rate del depósito` en USD, en lugar de su parte de la comisión configurada. Las cuotas sin depósito siguen con su parte configurada.
- **Comisión configurada «para comparar» en el formulario:** la suma de las partes configuradas de las cuotas elegidas, con el mismo reparto, no un % del bruto del depósito.
- **Pérdida contra Binance** de esas cuotas: sobre los Bs que entraron (`paid_bs − withheld_bs`), con la misma regla de hoy (Bs / Binance contra Bs / BCV).
- **Resumen de la venta y del módulo:** agregar «Comisión retenida» (real) junto a «Comisión esperada», para que se vea si Cashea cobró más de lo pactado.
- **Diferencia negativa** (se recibió más que el bruto): se permite guardar, porque la tasa que usa Cashea puede no ser la BCV del día. La pantalla lo avisa antes de guardar.
  - La parte negativa de cada cuota se guarda en `withheld_bs`, pero no entra al margen. Esas cuotas llevan comisión cero y la pérdida contra Binance se calcula sobre su `paid_bs` bruto, así que el sobrante no sube el margen.
  - El sobrante se muestra aparte en el depósito y en el resumen.

### Caja y bancos

- Los tres lugares que hoy leen las cuotas por `account_id` (`financed_income`, `balance_until` y el libro del día en `services/treasury.py`) suman además los depósitos no anulados de la cuenta, como un ingreso: «Depósito Cashea LIQ-00001 · referencia».
- Las cuotas de un depósito no tienen `account_id`, así que no se cuentan dos veces.

### Anular

- Se marca `is_cancelled` con fecha y usuario. Sus cuotas vuelven a «por cobrar»: se vacían los campos de cobro, `deposit_id` y `withheld_bs`.

### Quién puede (decidido el 14/12/2026: «ambos»)

- **Con permiso de ver márgenes** (lo mismo que exige hoy Ventas financiadas): registran, anulan y ven todo, desde Cobros o desde Cuotas por cobrar.
  - Ven también comisión configurada, retenido, diferencia y sobrante.
- **Personal de cobranzas** (con el módulo de facturación y sin permiso de márgenes): registran y anulan desde Cobros con una vista reducida.
  - Ven las cuotas con su monto en USD, el total en USD de las elegidas, el monto recibido, la cuenta, la referencia y el estado.
  - No ven comisión configurada, retenido, diferencia ni sobrante, ni en la pantalla ni en la respuesta del servidor.
  - El servidor quita esos campos según el permiso del usuario; no basta con esconderlos en la pantalla.
- **Vendedores** (rol de ventas): no registran ni ven depósitos.
- Cuotas por cobrar y el resto de Ventas financiadas siguen pidiendo el permiso de márgenes, como hoy.
- Límite conocido: con el total en USD y lo recibido en Bs, alguien con la tasa del día puede deducir la diferencia. Se acepta: lo que se protege es que no quede a la vista.

### Pantallas

- **Cobros:**
  - botón «Depósito de financiadora»;
  - pestaña o sección «Depósitos de financiadoras» con la lista (número, fecha, financiadora, cuotas, bruto, recibido, diferencia, estado);
  - detalle con las cuotas, anulación e impresión con los mismos botones de documento que los recibos.
- **Cuotas por cobrar:** «Cobrar con un depósito» abre el mismo formulario, con las cuotas elegidas ya marcadas. El cobro individual de una cuota se mantiene.
- **Detalle de la venta financiada:** cada cuota cobrada por depósito muestra su `LIQ-…` y lo retenido.
- **Recorrido guiado:** actualizar los pasos de Cuotas por cobrar y de Cobros.

### Demo

`publish_financed_demo` deja de marcar cuotas una por una. Agrupa las cuotas vencidas de cada financiadora por semana y crea un depósito por semana:
- recibido = bruto menos la comisión de la financiadora;
- de vez en cuando una diferencia algo mayor, para que el cuadre muestre algo que revisar;
- deja algunas cuotas vencidas sin depósito.

Las iniciales siguen cobradas en tienda, no por depósito.

## Parte 2: Venta rápida con varias formas de pago

Pedido del usuario el 14/12/2026, mientras se pospone el módulo de Caja: que en la venta rápida se pueda cobrar con varias formas de pago a la vez. Por ejemplo, parte en efectivo USD y el resto por pago móvil. Cubre también el pendiente «Inicial en pago mixto» de Ventas financiadas.

### Hoy

`QuickSaleIn` lleva una sola forma de pago: `currency`, `method`, `bank` y `reference`. Con ella se genera un recibo que paga toda la nota.

El IGTF (3 %) es todo o nada. Si la venta se cobra en USD, `igtf_applies` cae sobre el total de la nota.

### Cómo funciona

- **La pantalla** muestra una lista de pagos.
  - Empieza con uno, por el total, como hoy.
  - «Agregar otra forma de pago» suma una línea con forma de pago, monto, y banco y referencia cuando aplique.
  - La última línea se llena sola con lo que falta.
  - La pantalla muestra «Falta» o «Sobra» en USD y en Bs a la tasa BCV del día.
  - No deja cobrar hasta que la suma cubra el total.
- **La moneda** sale de la forma de pago, como hoy: Efectivo USD y Zelle son USD; el resto, Bs.
- **El vuelto** se calcula solo en una línea de efectivo (USD o Bs) y en su moneda, con el campo «Recibido» que ya existe. Lo que se registra es lo aplicado, no lo recibido.
- **Un recibo por línea de pago**, todos aplicados a la misma nota de entrega. Cada uno entra a su cuenta de Caja y bancos, como hoy. Esto es por fuerza: un recibo tiene una sola moneda y una sola cuenta.
- **IGTF opcional, nunca automático** (pedido del usuario el 15/12/2026).
  - La venta rápida muestra una casilla «Cobrar IGTF (3 %)», desmarcada por defecto. Solo se puede marcar si hay alguna línea en divisas.
  - Esto cambia lo de hoy: una venta pagada toda en USD ya no lleva IGTF solo; hay que marcar la casilla.
  - Con la casilla marcada, el IGTF es el 3 % de lo aplicado en divisas y se suma al total. El documento guarda la base gravada.
  - Ejemplo: nota de $100, el cliente paga $50 en efectivo USD y el resto por pago móvil, con la casilla marcada. El IGTF es $1,50, el total queda en $101,50, la línea en USD cubre $51,50 (base más IGTF) y el pago móvil cubre $50.
  - Sin la casilla, no hay IGTF, pague como pague.
  - Así queda igual que las cotizaciones y notas de Facturación, donde el IGTF ya es una casilla manual (`igtf_applies`, desmarcada por defecto). Solo la venta rápida lo ponía sola.
  - `totals()` y todos los lugares que leen el IGTF tienen que usar el IGTF guardado y no recalcularlo como todo o nada: impresión, devoluciones (que hoy prorratean el IGTF), comisiones y estado de cuenta. Hoy son unos 34 usos.
- **La inicial de una venta financiada** se cobra con la misma lista de pagos, y puede ser mixta.
  - Hoy la inicial guarda una sola forma de pago dentro de la cuota 0.
  - Con varias formas de pago, la cuota 0 guarda la primera. Las demás quedan en registros de cobro de esa cuota, cada uno con su cuenta, para que Caja y bancos reciba cada parte en su cuenta.
  - El detalle de cómo guardar esas partes queda a quien construya, sin romper la regla de no contar dos veces el dinero en Caja y bancos.
- **Reintentos.** La comprobación de reintento de hoy (`attempt_id`) compara un solo recibo. Debe comparar la lista completa de pagos, sin importar el orden.
- **Lo guardado** (la última forma de pago usada, en el navegador) sigue igual: se usa para la primera línea.

### Fuera de alcance

- Cobrar una misma nota en varias visitas: eso ya existe en Cobros como cobro parcial.
- Arqueo y turnos de caja: es el módulo de Caja, pospuesto.

### Pruebas

`scripts/smoke_operations.py` debe cubrir:
- una venta con USD y pago móvil (dos recibos, IGTF solo sobre la parte en USD, cada recibo en su cuenta);
- un reintento con la misma lista de pagos en otro orden, que no duplica;
- una devolución parcial de esa venta, con el IGTF prorrateado sobre el IGTF guardado;
- una inicial mixta en una venta financiada.

## Lo que queda al criterio de quien construya

- Nombres de endpoints y componentes, siguiendo los de `api/financing.py` y `cobranzas/`.
- Si la lista de depósitos va como pestaña dentro de Cobros o como sección debajo de los recibos.
- Cómo se ve el aviso de diferencia, con los estilos de avisos que ya existen.

## Pruebas

- **Autoprueba en `services/financing.py`:**
  - reparto de la diferencia que cuadra al céntimo;
  - margen con retención real en lugar del % configurado;
  - pérdida Binance sobre lo neto;
  - diferencia negativa que no suma como comisión.
- **`scripts/smoke_financing.py`:**
  - registrar un depósito, ver el ingreso en Caja y bancos y que las cuotas no se dupliquen;
  - anular y ver las cuotas de vuelta por cobrar;
  - intentar cubrir una cuota ya cobrada y que se rechace.
