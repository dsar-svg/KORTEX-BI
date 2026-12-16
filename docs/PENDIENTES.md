# Pendientes

## Orden de trabajo

1. Continuar planes y precios por los límites de IA, paquetes de consultas y consumo en la suscripción.
2. Migrar ventas históricas con la plantilla de KÓRTEX.
3. Migrar ventas financiadas con su propia plantilla vinculada a las ventas.
4. Reportes con datos propios, incluidos los históricos importados.
5. Fiscal.

## Migración de ventas históricas y financiadas

Ampliar Migración inicial después de planes y antes de reportes. Ofrecer dos plantillas Excel descargables, versionadas, con instrucciones, ejemplos separados, columnas obligatorias marcadas y listas de valores válidos. Vincular los archivos por empresa, sistema de origen e identificador estable de venta.

1. **Ventas históricas.** Hasta 12 meses para análisis. Una fila por línea con identificador de línea, documento, fecha y hora, cliente, SKU, almacén, canal, vendedor, cantidad, precio, costo histórico, descuento, impuestos, moneda, tasa y estado. Incluir devoluciones y anulaciones vinculadas al documento original.
2. **Ventas financiadas.** Incluir también operaciones anteriores que sigan abiertas. Hojas de condiciones, cuotas y liquidaciones. Vincular financiadora, orden, venta, nivel, inicial, comisión y su base, vencimientos, importes en USD, cobros reales con fecha, moneda y tasa, referencias y depósitos con su retención. Admitir un depósito para varias cuotas sin repetir el ingreso.

Antes de confirmar, mostrar vista previa, duplicados, errores por hoja y fila y totales por moneda. Conciliar el saldo de cada venta con cuotas, depósitos y saldos de apertura. Permitir corregir y reintentar sin duplicar. Registrar el lote y permitir reversión segura si no hay movimientos dependientes.

Respetar la fecha de corte. Las ventas históricas ya incluidas en la apertura no vuelven a descontar existencias ni a mover caja o generar deuda. Solo los saldos pendientes pasan a cobro y proyección. Validar con archivos reales de Treinta y Cashea, una venta parcialmente pagada y una segunda carga idéntica.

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
