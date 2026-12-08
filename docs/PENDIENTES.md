# Pendientes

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
