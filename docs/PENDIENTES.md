# Pendientes

## Orden de trabajo

1. ~~**Agente IA.**~~ Implementado y verificado en navegador con clave real el 17/12/2026: `tools.py` reutiliza las relaciones de `operation_reports` cuando la fuente es Operación + históricos, con enmascaramiento de costos/márgenes y alcance por almacén/canal. Se corrigieron el rechazo del `;` final en el SQL y la normalización de respuestas con clave `answer` en lugar de `markdown`.
2. ~~**Resúmenes automáticos.**~~ Implementado: `notification_service.py` y `n8n_hooks.py` usan `Analytics.for_report` y `Customers.for_report`; las empresas sin conector reciben una evaluación diaria de alertas. Verificado en pruebas sin envíos reales.
3. **Validación de apertura.** Probar las plantillas v1 con una exportación de Treinta y liquidaciones de Cashea. Comparar ventas por origen, devoluciones, utilidad, saldos y flujo de caja con un cierre real. Repetir la carga y comprobar que se mantiene el mismo resultado. (El ciclo sintético de plantillas v1, duplicados, reporte por origen y reversión ya pasó en navegador el 17/12/2026).
4. **Navegador y despliegue.** ~~Verificar alta de administradores Pulso, consumo de IA, carga y reversión, filtros, selector de fuente y Excel.~~ Hecho en local el 17/12/2026 (incluye dos correcciones al agente IA). Queda comprobar la revisión `0035` en el entorno de destino, los turnos de Conectado y el presupuesto mensual en el dashboard de OpenAI (la clave local no tiene scope `api.usage.read`).
5. **Caja (inspirado en OSPOS y Aureus ERP).** En curso: descuento global y redondeo de efectivo (USD/Bs) en Venta rápida, con persistencia en `sales_documents` (migración `0036`). La segunda inspección de Codex (`runs\claudex-n6dsr2yp`) dejó 12 correcciones pendientes (detalle en `Temp/claudex-loop/kortex-caja-descuento-redondeo/PLAN-REVIEW-LOG.md`), pendientes de aplicar antes de darla por cerrada. Quedan como siguientes entregas opcionales: turnos de caja con movimientos de efectivo (in/out) y tolerancia de diferencia, y reposición de inventario con stock mínimo/máximo y compras en tránsito.
6. **Fiscal.** Retomar después de completar la integración y las validaciones anteriores.

## Migración de ventas históricas y financiadas

Disponible en local desde la migración `0035`. El administrador de KÓRTEX ERP descarga los archivos en **Migración inicial → 4. Ventas históricas y financiadas**. Los datos deben copiarse a las plantillas v1, sin cambiar los encabezados. Las hojas de ejemplo quedan fuera de la importación. Cada archivo admite 20 MB y hasta 50.000 filas por hoja.

1. Define una fecha de corte inclusiva para la empresa. En el paso 3 carga los fiados pendientes con el mismo documento, nombre y saldo USD que en el histórico. Excluye las deudas con financiadoras. La reversión del histórico conserva los saldos del paso 3.
2. Sube **Ventas** con los últimos doce meses. Repite los datos de cabecera en cada línea. Usa un identificador estable de venta y otro por línea. Para devoluciones y anulaciones indica su propio documento, cantidades positivas e ID original. El histórico guarda la evidencia por línea para reportes, sin alterar inventario, caja ni deuda.
3. Con financiación habilitada, crea las financiadoras en el sistema. Usa el mismo origen y corte en ambos archivos, incluso si el segundo proviene de otra plataforma. En **Condiciones** usa el mismo ID de venta, total, costo, tasa y saldo USD. Se aceptan operaciones anteriores al período si siguen abiertas. Una cuota cobrada debe estar totalmente cubierta. Para una venta parcialmente cobrada deja sin datos de pago las cuotas pendientes.
4. En **Cuotas**, la inicial es la cuota 0. Registra el importe bruto cobrado y la retención asignada a cada cuota. En **Liquidaciones** registra cada depósito una sola vez e incluye todas sus cuotas en el mismo lote. El neto debe coincidir con el bruto menos las retenciones. Los cobros históricos no generan movimientos de tesorería. El calendario pendiente alimenta cobros y proyección con la comisión calculada sobre su base.
5. Revisa la vista previa y los errores por hoja y fila. Solo la confirmación guarda el lote. Una segunda carga omite registros idénticos. Para corregir datos confirmados revierte los lotes dependientes primero. Los cobros operativos, las aplicaciones a saldos y los depósitos vinculados pueden impedir la reversión.

La suite `python -m unittest scripts.test_history` desde `backend` incluye validaciones de Excel. Activa `TEST_HISTORY_LOCAL=1` para probar además PostgreSQL local en un esquema temporal. Falta la prueba con archivos reales de Treinta y Cashea. Los reportes propios leen `history_entries` de tipo `historicas` y excluyen las condiciones de financiación del total de ventas.

## Conector Galac (bloqueado: requiere una PC con permisos de administrador)

No existen respaldos públicos de Galac, Profit ni Saint. Galac es el único que publica sus instaladores, firmados, en su sitio. En la laptop del trabajo no se pudo instalar porque está en un dominio y Windows pide la aprobación de un administrador.

Pasos en una PC propia:

1. Descargar desde https://galac.com/centro-de-ayuda/administrativo/:
   - "Instalador de SQL Express 2019". Es un zip que contiene `SQL2019-SSEI-Expr.exe`, firmado por Microsoft.
   - "Instalador de Componentes Gálac" (`Instalar-Componentes-Galac.exe`, unos 67 MB).
   - "Administrativo versión 31.3" (unos 31 MB).
   - "Administrador de Base de datos" 4.83 (unos 7 MB).
2. Verificar la firma: `Get-AuthenticodeSignature <archivo>` debe mostrar INFOTAX (empresa de Galac) o Microsoft.
3. Instalar SQL Express sin ventanas, desde PowerShell como administrador:
   `SQL2019-SSEI-Expr.exe /Action=Install /Quiet /IAcceptSqlServerLicenseTerms /MediaPath=C:\SQLMedia`
4. Instalar los componentes y el Administrativo, crear una empresa de prueba y registrar algunas facturas e inventario.
5. Leer el esquema (`INFORMATION_SCHEMA.COLUMNS`) de facturas, líneas, productos, existencias y cuentas por cobrar.
6. Escribir `GalacAdapter` en `backend/app/adapters/` y devolver un `Snapshot` (`app/adapters/base.py`), igual que `Odoo17Adapter`.

## Profit Plus y Saint

Sus instaladores no son públicos: hay que pedirlos a un distribuidor. Profit crea una base "Demo" en SQL Server al instalarse. De Saint se sabe que las facturas están en `SAFACT` y sus líneas en `SAITEMFAC`, unidas por `TipoFac` y `NumeroD`.

## Ventas Cashea por contrato (propuesta, pendiente de aprobación)

La API pública de Cashea (https://docs.cashea.app) solo maneja el inventario del marketplace. No tiene endpoints de órdenes ni de cuotas. Propuesta para no depender de un CSV:

1. Soporte indica cómo registra cada empresa sus ventas Cashea en su sistema: método de pago, diario, cliente o serie.
2. Soporte carga el contrato una sola vez por empresa: modalidad (cuotas o pronto pago), % de inicial promedio, número de cuotas, frecuencia de 14 días y comisión.
3. KÓRTEX calcula el calendario de cada factura y lo suma al planificador de caja.

Las fechas son exactas, porque Cashea cobra cada 14 días y cubre los atrasos. El número de cuotas por venta es un promedio.
