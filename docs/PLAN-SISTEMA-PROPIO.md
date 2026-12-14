# KÓRTEX como sistema administrativo propio

Decisiones del 9 dic 2026:

- KÓRTEX deja de depender de Odoo, Profit o Galac y pasa a ser el sistema administrativo de la empresa.
- Al principio se emiten notas de entrega sin validez fiscal. Cada documento tiene una serie fiscal o no fiscal, para conectar después una imprenta digital autorizada por el SENIAT sin rehacer nada.
- Se empieza por Ventas financiadas (Cashea y otras apps), con el cálculo de pérdida de margen por diferencial cambiario.
- Tasas: BCV descargada sola cada día. Binance P2P automática si la fuente responde de forma estable; si no, carga manual.

## Arquitectura

Los módulos nuevos escriben en tablas propias. El BI actual (Pulso, Ventas, Finanzas, Inventario, Clientes) sigue leyendo las tablas unificadas (`unified_invoices`, `unified_products`, `warehouse_stock`, `finance_*`). El sistema propio las alimenta igual que hoy lo hace el conector de Odoo, así que los tableros no se reescriben.

Los conectores de Odoo y Excel no se borran hasta que el sistema propio cubra a los clientes que los usan.

## Fase 1: Ventas financiadas y tasas

Datos:

- **Tasas de cambio** (`exchange_rates`): fecha, fuente (BCV, Binance, manual) y tasa en Bs por USD. Una tarea diaria descarga la BCV. Binance se calcula como la mediana de los primeros anuncios de compra USDT/VES. Si falta un día (fin de semana o feriado), se usa la última tasa vigente.
- **Proveedores de financiamiento** por empresa: Cashea, Krece, Lysto u otro. Comisión, frecuencia de cuotas, número de cuotas y % de inicial por defecto.
- **Venta financiada**: cliente, fecha, proveedor, productos con su costo y precio en USD, tasa base del día y monto en Bs.
- **Cuotas**: número, fecha esperada, Bs fijados a la tasa base, fecha y Bs realmente cobrados.

Cálculo, igual que en `Diferencial_Cambiario_Venta_Cashea_100USD.xlsx`:

1. El precio en USD se pasa a Bs con la tasa BCV del día de la venta y se divide en cuotas iguales en Bs.
2. Cada cuota cobrada se vuelve a pasar a USD con la tasa del día de cobro, BCV y Binance.
3. El costo se reparte en partes iguales entre las cuotas.
4. Se muestra por cuota: USD cobrados, diferencial cambiario, margen acumulado y % sobre lo cobrado.
5. Resumen: margen esperado, margen final, margen perdido en USD y en %, pérdida por la brecha BCV-Binance del día de la venta y variación de la tasa.
6. A diferencia del Excel, se descuenta la comisión del proveedor. IGTF e impuestos quedan fuera, igual que en el Excel.

Pantallas:

- Registrar una venta financiada (formulario y carga por Excel) y marcar cuotas cobradas.
- Detalle de una venta con la tabla de cuotas y el resumen, como el Excel.
- Reporte: margen perdido por mes, por proveedor y por producto ("depreciación de utilidad" por producto).
- Tasas: histórico BCV y Binance, con carga manual.

## Fases siguientes

2. **Inventario**: productos, almacenes, entradas, salidas, traslados, ajustes y costo promedio.
3. **Facturación**: notas de entrega en USD y Bs con tasa BCV, IVA e IGTF, series y anulaciones. Una venta financiada nace de una nota de entrega.
4. **Cuentas por cobrar** (hecha): saldo por nota de entrega a crédito, cobros en USD o Bs con abonos parciales, antigüedad por cliente y estado de cuenta. Las notas de contado se cobran solas al confirmarlas. Las financiadas no entran: el cliente le paga a la financiadora, y sus cuotas se siguen en Ventas financiadas.
5. **Cuentas por pagar**: compras, proveedores, vencimientos y pagos.
6. **Comisiones**: por vendedor, con escalas según el margen exacto de utilidad de cada línea. Cada tramo determina el porcentaje sobre la venta neta (sin IVA ni IGTF). Reglas con vigencia; las ventas y devoluciones guardan su tasa e importe, y las anulaciones agregan contra-movimientos sin reescribir períodos anteriores. Queda antes de Reportes con datos propios.
7. **Reportes con datos propios**: ventas y utilidad, inventario valorizado, cuentas por cobrar/pagar y flujo de caja.
8. **Fiscal**: integración con una imprenta digital autorizada (número de control y PDF fiscal).

## Pendiente de verificar

- Que la página del BCV y el endpoint público de Binance P2P respondan desde el servidor de producción. Ninguno de los dos es una API oficial, y la página del BCV suele tener problemas de certificado.
- Qué imprenta digital contratar para la Fase 7.
