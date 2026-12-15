# Depósitos de financiadora y pago mixto — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Registrar los depósitos semanales de Cashea ligados a las cuotas que cubren, con la comisión real en el margen, y permitir varias formas de pago (con IGTF opcional) en la venta rápida.

**Architecture:**
- Documento nuevo `FinancingDeposit` con su servicio (`services/deposits.py`) y su API (`api/deposits.py`). La API sirve a Cobros con vista completa o reducida según el permiso de márgenes.
- Las cuotas cubiertas guardan `deposit_id` y `withheld_bs`. Caja y bancos suma el depósito y no las cuotas.
- La venta rápida pasa de una forma de pago a una lista. Genera un recibo por línea, y el IGTF queda opcional sobre la base en divisas guardada en `SalesDocument.igtf_base`.

**Tech Stack:** FastAPI + SQLAlchemy async + Alembic (backend, `.venv` Python 3.12), Next.js 16 + React 19 + Tailwind (frontend).

**Spec:** `docs/superpowers/specs/2026-12-14-depositos-financiadora-design.md`

## Cómo ejecutar este plan (decidido por el usuario el 15/12/2026)

- **Una tarea a la vez, con revisión por tarea:** `superpowers:subagent-driven-development`. Un agente nuevo implementa cada tarea y otro la revisa antes de empezar la siguiente; al final, una revisión de todo.
- **Se ejecuta en otra PC.** Primero seguir «Puesta en marcha en otra PC» en `docs/ESTADO-ACTUAL.md` y levantar la base, la API (8001) y el frontend (3000).
- **Usar las skills y los plugins para agilizar el trabajo:**
  - `superpowers:systematic-debugging` ante cualquier falla;
  - `superpowers:verification-before-completion` antes de cerrar cada tarea;
  - Codex (`/codex:review` o `/codex:adversarial-review`) al terminar las tareas 2, 3, 8 y 9, que tocan montos, comisiones e IGTF;
  - `impeccable` en las tareas 6 y 10, que son pantallas;
  - el navegador integrado de Claude para las verificaciones en pantalla;
  - `code-review` antes de cada push.

## Global Constraints

- **Texto en español** de Venezuela, como el resto de la app. Montos con `money()` y `number()` de `frontend/src/lib/utils.ts`.
- **Numeración** `LIQ-00001` por empresa: 5 dígitos, prefijo `LIQ`.
- **IGTF** 3 % (`IGTF_PCT` en `services/documents.py`), nunca automático en la venta rápida. Casilla «Cobrar IGTF (3 %)» desmarcada por defecto.
- **Formas de pago en divisas:** `{"Efectivo USD", "Zelle"}` (`USD_METHODS` en `api/financing.py`). El resto son en Bs.
- **Tolerancia** de cuadre entre la suma de pagos y el total: 0,01 USD.
- **Concurrencia:** todo cobro, depósito o anulación toma primero `lock_tenant(db, tenant_id)`.
- **Errores de negocio:** `DocumentError` en servicios, convertido a `HTTPException(422)` en la API, como en `api/financing.py`.
- **Comisión esperada:** se reparte solo entre las cuotas 1..n según su peso en USD. La cuota 0 (inicial) lleva parte cero.
- **No subir a git** `.claude/`, `backend/.env`, `frontend/.impeccable/`, `output/presentaciones/` ni `KORTEX-Presentacion-comercial.pdf`.

**Cómo se prueba en este proyecto:**
- Autopruebas con `assert` en el `if __name__ == "__main__":` de cada servicio. Se corren con `cd backend && .venv/Scripts/python.exe -m app.services.<módulo>`.
- Pruebas de punta a punta en `backend/scripts/smoke_*.py` contra la API local: preview `api` en 8001 y `web` en 3000, base de prueba en el puerto 5433.
- Se corren con `cd backend && KORTEX_EMAIL=<dueño de TechCore del seed> KORTEX_PASSWORD=<su clave del seed> .venv/Scripts/python.exe scripts/smoke_<x>.py`. Deben terminar sin líneas `FALLA`.

## Review Focus

1. **Dos personas registran a la vez depósitos con la misma cuota.** El segundo debe fallar con 409 y nombrar la cuota. Ni la cuota ni Caja y bancos cuentan doble. Prueba en la Task 3.
2. **Depósito en una fecha sin tasa BCV.** Debe dar 422 con la fecha en el mensaje, no un error 500. Prueba en la Task 3.
3. **Anular un depósito y volver a cubrir las mismas cuotas con otro.** Debe funcionar, y el saldo de la cuenta debe volver y luego subir una sola vez. Prueba en la Task 5.
4. **Pago mixto con redondeo en Bs.** Si la suma de los pagos difiere del total en 1 céntimo, se acepta y la nota queda pagada exacta, sin saldo de 0,01. Prueba en la Task 9.
5. **Usuario de cobranzas sin permiso de márgenes que pide el detalle o la lista de depósitos.** La respuesta JSON no trae `withheld_bs`, `expected_commission`, `difference_bs` ni `surplus_bs`. Prueba en la Task 5.

---

### Task 1: Esquema (migración 0030 y modelos)

**Files:**
- Create: `backend/alembic/versions/0030_financing_deposits.py`
- Modify: `backend/app/models/financing.py` (clase nueva `FinancingDeposit`, `FinancedInstallmentPart` y columnas de `FinancedInstallment`)
- Modify: `backend/app/models/operations.py` (`SalesDocument.igtf_base`)
- Modify: `backend/app/models/__init__.py` (exportar las clases nuevas)

**Interfaces:**
- Produces:
  - **`FinancingDeposit`**, tabla `financing_deposits`. Campos:
    - `id`, `tenant_id`;
    - `provider_id` (FK `financing_providers`, RESTRICT);
    - `number: int`, `deposit_date: date`;
    - `account_id` (FK `cash_accounts`, RESTRICT, index);
    - `amount_bs: MONEY`, `bcv_rate: RATE`;
    - `reference: str|None (80)`, `notes: str|None (500)`;
    - `is_cancelled: bool` (default false), `cancelled_at: datetime|None`, `cancelled_by: UUID|None` (FK `users`, SET NULL);
    - `created_at`, `created_by: UUID|None` (FK `users`, SET NULL).
    - Único `(tenant_id, number)`. Agregar `cancellation_reason` (500), obligatorio al anular.
  - **`FinancingDepositLine`**, detalle histórico inmutable con FK al depósito (RESTRICT), UUID originales de venta y cuota preservados aunque se borre una venta manual, referencia, cliente, número de cuota, monto USD, bruto Bs, diferencia Bs y comisión esperada USD. Único por depósito y cuota. Exportar el modelo e incluirlo en ambas direcciones de la migración.
  - **`FinancedInstallment.deposit_id: UUID|None`** (FK `financing_deposits`, RESTRICT, index) y **`FinancedInstallment.withheld_bs: MONEY|None`**.
  - **`FinancedInstallmentPart`**, tabla `financed_installment_parts`: las partes adicionales de una inicial mixta. Campos:
    - `id`;
    - `installment_id` (FK, CASCADE, index);
    - `currency: str(3)`, `amount: MONEY`, `amount_usd: MONEY`;
    - `payment_method: str(40)`, `bank: str|None (80)`, `reference: str|None (80)`;
    - `account_id` (FK `cash_accounts`, RESTRICT, index, nullable).
  - **`SalesDocument.igtf_base: MONEY|None`**: base en USD gravada con IGTF. Nulo = IGTF sobre el total, como hoy.

- [ ] **Step 1:** Escribir la migración 0030 (`down_revision = '0029'`) con el estilo de `0029_financing_levels.py`: `op.f(...)` para nombres de FK e índices, y `downgrade()` que deshace todo en orden inverso.
- [ ] **Step 2:** Agregar las clases y columnas en los modelos, y exportarlas en `app/models/__init__.py`.
- [ ] **Step 3:** Probar que la migración sube y baja.
  Run: `cd backend && .venv/Scripts/alembic.exe upgrade head && .venv/Scripts/alembic.exe downgrade -1 && .venv/Scripts/alembic.exe upgrade head`
  Expected: sin errores; `alembic current` muestra `0030 (head)`.
- [ ] **Step 4:** Commit `Depósitos de financiadora: esquema (migración 0030)`.

### Task 2: Cálculo: reparto del depósito y margen con comisión real

**Files:**
- Modify: `backend/app/services/financing.py` (`Installment`, `margin`, función nueva y autoprueba)
- Modify: `backend/app/api/financing.py:157-170` (`evaluate` pasa `withheld_bs` y `bcv_rate` del depósito)

**Interfaces:**
- Consumes: columnas de la Task 1.
- Produces:
  - **`split_deposit(amounts_usd: list[Decimal], bcv_rate: Decimal, received_bs: Decimal) -> list[tuple[Decimal, Decimal]]`**: devuelve `(gross_bs, withheld_bs)` por cuota, en el mismo orden.
    - `gross_bs = money(usd × bcv_rate)` con `ROUND_HALF_UP`.
    - La diferencia `sum(gross) − received` se reparte por peso en USD, redondeada al céntimo. El resto va a la última cuota.
    - `sum(withheld) == sum(gross) − received` exacto. Puede ser negativa.
  - **`Installment`** gana `withheld_bs: Decimal | None = None` y `deposit_rate: Decimal | None = None`.
  - **`margin(...)`**, misma firma:
    - La comisión configurada se reparte con `share_i = amount_usd_i / Σ amount_usd (cuotas number ≥ 1)`; la cuota 0 lleva cero.
    - Cuota con `withheld_bs > 0`: su comisión es `withheld_bs / deposit_rate`, y la pérdida Binance se calcula sobre `paid_bs − withheld_bs`.
    - Cuota con `withheld_bs ≤ 0`: comisión 0, y la pérdida Binance sobre `paid_bs` (el sobrante no sube el margen).
    - El `summary` agrega `commission_withheld` (suma en USD de las retenciones positivas) y `surplus_bs` (suma de `−withheld_bs` de las negativas).

- [ ] **Step 1: Autopruebas que fallan** (al final del bloque `__main__` de `services/financing.py`):

```python
parts = split_deposit([D("20"), D("20"), D("10")], D("100"), D("4750"))
assert [g for g, _ in parts] == [D("2000.00"), D("2000.00"), D("1000.00")]
assert sum(w for _, w in parts) == D("250.00") and parts[0][1] == D("100.00") and parts[2][1] == D("50.00")
odd = split_deposit([D("10"), D("10"), D("10")], D("100"), D("2999.99"))
assert sum(w for _, w in odd) == D("0.01")  # el céntimo va a la última
down = schedule(D(100), D(100), date(2026, 11, 1), D(40), 3, 14)  # inicial $40 + 3 × $20
# comisión 5 % = $5, toda en las cuotas 1..3: la inicial no lleva comisión
for item in down:
    if item.number:
        item.paid_date, item.paid_bs = date(2026, 11, 15), item.amount_usd * 100
        item.currency, item.withheld_bs, item.deposit_rate = "VES", D("100"), D("100")  # $1 real por cuota
    else:
        item.paid_date, item.paid_bs, item.currency = date(2026, 11, 1), D("4000"), "USD"
real = margin(D(100), D(70), D(5), D(100), date(2026, 11, 1), down, lambda d: D(100), lambda d: D(100), today=date(2026, 11, 30))
assert q(real["summary"]["commission_withheld"]) == D("3.00") and q(real["summary"]["margin_bcv"]) == D("27.00")
for item in down:
    if item.number:
        item.withheld_bs = D("-50")  # sobrante: no sube el margen ni cuenta como comisión
extra = margin(D(100), D(70), D(5), D(100), date(2026, 11, 1), down, lambda d: D(100), lambda d: D(110), today=date(2026, 11, 30))
assert q(extra["summary"]["margin_bcv"]) == D("30.00") and extra["summary"]["surplus_bs"] == D("150")
assert q(extra["summary"]["exchange_loss_binance"]) == q(D("6000") / 100 - D("6000") / 110)
```

- [ ] **Step 2:** Verificar que fallan.
  Run: `cd backend && .venv/Scripts/python.exe -m app.services.financing`
  Expected: `NameError: split_deposit`.
- [ ] **Step 3:** Implementar `split_deposit` y los cambios de `margin`. En `api/financing.py`, `evaluate`:
  - pasa `withheld_bs=item.withheld_bs`;
  - pasa `deposit_rate` con la `bcv_rate` del depósito de la cuota. Se carga en `load_sales` con un `select(FinancingDeposit.id, FinancingDeposit.bcv_rate)` de los `deposit_id` presentes.
- [ ] **Step 4:** Verificar que pasan todas las autopruebas, también las anteriores.
  Run: el mismo comando. Expected: sin salida, código 0.
- [ ] **Step 5:** Commit `Margen con la comisión real retenida por la financiadora`.

### Task 3: Servicio de depósitos (crear y anular)

**Files:**
- Create: `backend/app/services/deposits.py`
- Modify: `backend/app/api/financing.py` (`pay_installment` y `delete_sale` rechazan cuotas en depósito; se elimina `pay_many` y `BatchPaymentIn`)

**Interfaces:**
- Consumes: `split_deposit` (Task 2), modelos (Task 1), `lock_tenant`, `RateBook`.
- Produces:
  - **`async create_deposit(db, tenant_id: UUID, user_id: UUID, provider_id: UUID, deposit_date: date, account_id: UUID, amount_bs: Decimal, reference: str | None, notes: str | None, installment_ids: list[UUID]) -> FinancingDeposit`**. Sin commit. Valida:
    - la financiadora es de la empresa;
    - la cuenta es de la empresa, activa y en `VES`;
    - `amount_bs > 0`;
    - las cuotas existen, son de esa financiadora, `number ≥ 1` y no están cobradas (si alguna lo está, `DepositConflict` con su venta y número);
    - hay tasa BCV del día (`RateBook.get("bcv", deposit_date)`; si no hay, `DocumentError` con la fecha `dd/mm/aaaa`);
    - la fecha no es futura (`business_today()`).
    Toma `lock_tenant` y el número con `pg_advisory_xact_lock(hashtext('liq:{tenant_id}'))` más `max+1`. Llena en cada cuota `paid_date`, `paid_bs=gross`, `currency="VES"`, `paid_amount=gross`, `payment_method="Depósito de financiadora"`, `bank=account.name[:80]`, `reference`, `deposit_id`, `withheld_bs`, y deja `account_id=None`. Probar una cuenta de 120 caracteres y mostrar su nombre completo desde la cuenta vinculada al depósito.
  - **`class DepositConflict(DocumentError)`**: la API la convierte en 409.
  - Al crear, guardar las líneas históricas en la misma transacción que las cuotas.
  - **`async cancel_deposit(db, deposit: FinancingDeposit, user_id: UUID, reason: str) -> None`**: tomar `lock_tenant`, releer el depósito y validar motivo y estado. Guardar motivo, usuario, fecha y estado anulado. Limpiar el cobro y el vínculo activo solo de las cuotas que todavía pertenecen al depósito. Conservar las líneas.
  - **`deposit_label(number: int) -> str`** → `f"LIQ-{number:05d}"`.

- [ ] **Step 1: Prueba que falla.** Agregar a `scripts/smoke_financing.py` una sección «Depósitos» que:
  - cree una venta con 3 cuotas;
  - llame `POST /depositos` (Task 5) con dos cuotas y luego otra vez con una de ellas: `refused`, y el código debe ser 409;
  - llame con `deposit_date` anterior a cualquier tasa cargada (`2000-01-03`): 422 con «03/01/2000» en el texto;
  - intente `PATCH /financiamiento/cuotas/{id}` con `paid_date: null` sobre una cuota en depósito: 409.

  Esta sección depende de la Task 5. Hasta entonces, la verificación de esta tarea es la autoprueba del Step 2.
- [ ] **Step 2: Autoprueba** en `services/deposits.py` (`__main__`): `assert deposit_label(7) == "LIQ-00007"`. La lógica con base de datos se prueba en el smoke de la Task 5.
- [ ] **Step 3:** Implementar el servicio. En `api/financing.py`:
  - `pay_installment`: deshacer o cobrar una cuota con `deposit_id` → 409 «Esta cuota está en LIQ-xxxxx. Anula ese depósito para corregirla.»;
  - `delete_sale`: si alguna cuota tiene `deposit_id`, 409 con el mismo texto;
  - borrar `pay_many`.
- [ ] **Step 4:** Run: `cd backend && .venv/Scripts/python.exe -m app.services.deposits`. Expected: código 0.
- [ ] **Step 5:** Commit `Servicio de depósitos de financiadora`.

### Task 4: Caja y bancos cuenta el depósito, no sus cuotas

**Files:**
- Modify: `backend/app/services/treasury.py` (función nueva `deposit_income`; uso en `balance_until` ~l.120, en la lista de movimientos ~l.163 y en `day_book` ~l.262)
- Test: `backend/scripts/smoke_treasury.py`

**Interfaces:**
- Consumes: `FinancingDeposit`, `FinancedInstallmentPart` (Task 1).
- Produces:
  - **`deposit_income(account: CashAccount)`**: select de `(deposit_date, number, provider_name, reference, amount_bs)` de depósitos no anulados de la cuenta. Evento `{"label": f"Depósito {proveedor} LIQ-{n:05d}", "detail": reference or "", "kind": "income", "seq": 0}`.
  - **`part_income(account)`**: igual que `financed_income`, pero para `FinancedInstallmentPart`. Lo usa la Task 9; se suma aquí para tocar `treasury.py` una sola vez.

- [ ] **Step 1: Prueba que falla** en `smoke_treasury.py`. Crear una cuenta VES; registrar un depósito de 2 cuotas por `Bs 1.000` (vía `POST /depositos`); `balance(cuenta)` sube exactamente `1000`; el libro del día (`GET /tesoreria/cierre?account_id=…&day=hoy`) trae un solo movimiento «Depósito … LIQ-».
- [ ] **Step 2:** Run el smoke. Expected: `FALLA` en el saldo.
- [ ] **Step 3:** Implementar `deposit_income` y `part_income` y sumarlos en los tres lugares.
- [ ] **Step 4:** Run el smoke. Expected: sin `FALLA`.
- [ ] **Step 5:** Commit `Caja y bancos: depósitos de financiadora como un solo ingreso`.

### Task 5: API de depósitos con vista completa o reducida

**Files:**
- Create: `backend/app/api/deposits.py`
- Modify: `backend/app/main.py:7` (registrar `deposits.router`)
- Modify: `backend/app/api/financing.py` (`sale_detail`: cada cuota con `deposit_number` y `withheld_bs`; `sales`: `totals` suma `commission_withheld`)
- Test: `backend/scripts/smoke_financing.py`

**Interfaces:**
- Consumes: `create_deposit`, `cancel_deposit`, `deposit_label`, `DepositConflict` (Task 3), `split_deposit` (Task 2), `modules_for` (`app/core/access.py`).
- Produces (prefijo `/depositos`):
  - **`deposit_access`**: dependencia que devuelve `(user, tenant, db, full: bool)`.
    - Rol `SALES_REP` → 403.
    - Se exige `"facturacion"` o `"finanzas"` en `modules_for(user, tenant)`; si no, 403.
    - `full = user.can_view_margins and "finanzas" in modules_for(user, tenant)`.
  - `GET /depositos/cuotas?provider_id=` → cuotas por cobrar de esa financiadora con `number ≥ 1`: `[{id, sale_id, number, due_date, amount_usd, customer_name, reference, days_overdue}]`.
  - `POST /depositos/vista-previa` `{provider_id, deposit_date, amount_bs, installment_ids}` → `{bcv_rate, gross_bs, received_bs, total_usd}`. Si `full`, agrega `difference_bs`, `difference_pct`, `expected_commission_bs` (la parte configurada de esas cuotas × `bcv_rate`) y `surplus_bs`.
  - `POST /depositos` `{provider_id, deposit_date, account_id, amount_bs, reference, notes, installment_ids}` → `201 {id, number}`. `DepositConflict` → 409; otro `DocumentError` → 422.
  - `GET /depositos` → lista `[{id, number, deposit_date, provider, account, installments: int, received_bs, gross_bs, is_cancelled}]`, más `difference_bs` si `full`.
  - `GET /depositos/{id}` → cabecera más `installments: [{customer_name, reference, number, amount_usd, gross_bs}]`, más `withheld_bs` por cuota y totales de diferencia si `full`.
  - `POST /depositos/{id}/anular` recibe `{reason}` desde el formulario de anulación → 204. Listado y detalle consultan las líneas históricas y respetan los permisos de margen. La pantalla identifica la retención como estimada mientras se verifica el contrato.
  - Prueba de historial: anular y volver a cobrar las cuotas en otro depósito. Verificar que el primero conserva importes, cuotas, motivo, fecha y responsable y que el saldo solo suma el segundo. Repetir con permisos reducidos.
  - Quitar los campos debe hacerse en el servidor: la vista reducida no los calcula ni los envía.

- [ ] **Step 1: Pruebas que fallan** en `smoke_financing.py`, además de las de la Task 3:
  - con el dueño: crear un depósito de 2 cuotas → 201, y `GET /depositos/{id}` trae `withheld_bs`;
  - anular → las 2 cuotas reaparecen en `GET /depositos/cuotas`;
  - volver a depositarlas → 201, y el saldo de la cuenta sube una sola vez respecto del inicio;
  - crear con `POST /team` un usuario de cobranzas `{"email": f"cobranzas-{RUN}@prueba.invalid", "password": <generada>, "full_name": "Cobranzas prueba", "role": "area_manager", "allowed_modules": ["facturacion"], "can_view_margins": false}`. Iniciar sesión con él en otro `httpx.Client` y verificar:
    - `GET /depositos` y `GET /depositos/{id}` responden 200;
    - su JSON no contiene `withheld_bs`, `expected_commission_bs`, `difference_bs` ni `surplus_bs`;
  - el mismo alta con `"role": "sales_rep"` → su `GET /depositos` da 403.
  - Si el plan del usuario de prueba no incluye el módulo `facturacion`, usar el dueño de un tenant que lo tenga (ver `seed.py`).
- [ ] **Step 2:** Run: `scripts/smoke_financing.py`. Expected: `FALLA` (404 en `/depositos`).
- [ ] **Step 3:** Implementar `api/deposits.py`, registrarlo y ajustar `sale_detail` y `sales`.
- [ ] **Step 4:** Run `smoke_financing.py` y `smoke_treasury.py`. Expected: sin `FALLA`.
- [ ] **Step 5:** Commit `API de depósitos de financiadora con vista según permiso`.

### Task 6: Pantallas de depósitos (Cobros y Cuotas por cobrar)

**Files:**
- Create: `frontend/src/app/(client)/cobranzas/deposits.tsx`
- Modify: `frontend/src/app/(client)/cobranzas/receivables.tsx` (vista `cobros`: botón y sección)
- Modify: `frontend/src/app/(client)/finanzas/ventas-financiadas/financed.tsx`:
  - `PendingInstallments` (~l.119-190): «Cobrar con un depósito» abre `DepositForm` con las cuotas elegidas;
  - `SaleDetail` (~l.191-268): `LIQ-` y retenido por cuota;
  - resumen: «Comisión retenida» junto a la esperada.
- Modify: `frontend/src/components/tour/steps/billing.ts` (`/cobranzas/cobros`) y `steps/finance.ts` (`/finanzas/ventas-financiadas/cuotas`)

**Interfaces:**
- Consumes: endpoints de la Task 5.
- Produces:
  - `export function DepositForm({ providerId, preselected, onSaved, onClose }: { providerId?: string; preselected?: string[]; onSaved: (id: string) => void; onClose: () => void })`;
  - `export function DepositList({ onOpen }: { onOpen: (id: string) => void })`;
  - `export function DepositDetail({ id, onClose, onCancelled }: { id: string; onClose: () => void; onCancelled: () => void })`.

- [ ] **Step 1:** Construir `DepositForm`:
  - financiadora (select), cuotas con casillas, fecha (hoy por defecto), cuenta en Bs (select de `/tesoreria/cuentas` filtrado a VES), monto recibido, referencia y nota;
  - cada cambio pide `POST /depositos/vista-previa`, con espera de 300 ms entre cambios;
  - muestra los campos que vengan;
  - aviso con los estilos existentes si `difference_bs < 0` («Llegó más de lo esperado…») o si `difference_pct` supera la comisión configurada en más de 2 puntos.
- [ ] **Step 2:** `DepositList` y `DepositDetail`. El detalle usa `DocumentActions` (`components/ui`) para imprimir, igual que el detalle de recibo, y tiene «Anular depósito» con confirmación.
- [ ] **Step 3:** Integrar:
  - en Cobros, botón «＋ Depósito de financiadora» junto a «＋ Registrar cobro» y la sección «Depósitos de financiadoras» debajo de los recibos;
  - en Cuotas por cobrar, el botón existente;
  - en `SaleDetail` y el resumen, los campos nuevos.
  - Actualizar los pasos del recorrido.
- [ ] **Step 4:** Verificar.
  Run: `cd frontend && npx tsc --noEmit -p .`. Expected: sin errores.
  Luego, en el preview `web` (con rebuild):
  - como dueño, registrar un depósito desde Cobros y verlo en la lista, en el detalle de la venta y en Caja y bancos;
  - como usuario de cobranzas, ver que el formulario y el detalle no muestran comisión ni diferencia;
  - revisar a 375 px que el formulario no desborda.
- [ ] **Step 5:** Commit `Pantallas de depósitos de financiadora`.

### Task 7: Demo con depósitos semanales

**Files:**
- Modify: `backend/app/services/demo_service.py` (`publish_financed_demo`)

**Interfaces:**
- Consumes: `create_deposit` (Task 3).

- [ ] **Step 1:** Reemplazar el cobro cuota por cuota de las cuotas `number ≥ 1`:
  - agrupar las vencidas por financiadora y por semana ISO del vencimiento;
  - por grupo, `create_deposit(...)` con fecha = el viernes de esa semana (o hoy, si es posterior), `received = Σ gross × (1 − comisión/100)`, y una de cada cuatro semanas con 1 % menos;
  - dejar ~15 % de cuotas vencidas fuera de los depósitos;
  - cuenta: una cuenta VES «Banesco Demo», creada si no existe.

  Antes de borrar las ventas `DEMO-FIN-`, borrar sus depósitos: los que tengan cuotas de esas ventas. Las iniciales siguen como hoy.
- [ ] **Step 2:** Run el script de verificación de la demo (`scratchpad/demo_fin_check.py`, adaptado para imprimir los depósitos). Expected: hay depósitos, tres corridas seguidas no duplican nada, y `commission_withheld > 0`.
- [ ] **Step 3:** Commit `Demo: depósitos semanales de Cashea y Krece`.

### Task 8: IGTF sobre una base guardada

**Files:**
- Modify: `backend/app/services/documents.py:39-49` (`totals`)
- Modify: todos los llamados a `totals(` que pasan `X.igtf_applies, X.exchange_rate` (`api/operations.py`, `api/returns.py`, `services/returns.py`, `services/receivables.py` y los que muestre el grep)

**Interfaces:**
- Produces: **`totals(lines, igtf_applies: bool, rate: Decimal, igtf_base: Decimal | None = None) -> dict`**. Con `igtf_applies` y `igtf_base` no nulo, `igtf = money(igtf_base × IGTF_PCT / 100)`. Si no, como hoy.

- [ ] **Step 1: Autoprueba** en el `__main__` de `services/returns.py` (ya tiene una para el IGTF prorrateado):

```python
partial = totals(original_lines, True, Decimal(1), igtf_base=Decimal("50"))
assert partial["igtf"] == Decimal("1.50")
half = cumulative_amounts({UUID(int=1): Decimal(1)}, original_lines, {}, {"subtotal": ZERO, "tax": ZERO, "igtf": ZERO}, partial)
assert half["igtf"] <= partial["igtf"]  # la devolución prorratea el IGTF guardado, no el del total
```

  Ajustar `original_lines` para que su total sea al menos 50.
- [ ] **Step 2:** Run: `.venv/Scripts/python.exe -m app.services.returns`. Expected: falla por el argumento desconocido.
- [ ] **Step 3:** Implementar y pasar `X.igtf_base` en cada llamado.
  Verificación: `grep -rn "igtf_applies, [a-z_.]*exchange_rate)" app` no devuelve nada.
- [ ] **Step 4:** Run la autoprueba y `scripts/smoke_returns.py`. Expected: sin fallas.
- [ ] **Step 5:** Commit `IGTF sobre una base guardada por documento`.

### Task 9: Venta rápida con varias formas de pago (backend)

**Files:**
- Modify: `backend/app/api/operations.py:699-826` (`QuickSaleIn`, `quick_sale`)
- Test: `backend/scripts/smoke_operations.py`

**Interfaces:**
- Consumes: `totals(..., igtf_base)` (Task 8), `register_payment` (`services/receivables.py:134`), `FinancedInstallmentPart` (Task 1), `part_income` (Task 4).
- Produces:
  - **`class QuickPaymentIn(BaseModel)`**: `method: str (1..40)`, `amount: Decimal > 0` (en la moneda del método), `bank: str|None`, `reference: str|None`.
  - **`QuickSaleIn`**: reemplaza `currency`, `method`, `bank` y `reference` por `payments: list[QuickPaymentIn]` (máx. 6) y `igtf: bool = False`. Es obligatoria al menos una línea, salvo en una venta financiada cuya inicial redondeada es cero.
  - **Moneda por línea:** `"USD" if method in USD_METHODS else "VES"`.
  - **Reglas** (`T` = total sin IGTF, `B` = Σ líneas VES en USD a la tasa del documento, `U` = Σ líneas USD):
    - `igtf` exige alguna línea USD;
    - `igtf_base = T − B` si `igtf`, y `None` si no; `igtf_applies = igtf`;
    - debe cumplirse `|U + B − total| ≤ 0.01`, con `total = T + IGTF`; si no, 422 «Los pagos suman X y el total es Y».
  - **Un `register_payment` por línea**, con `allocations=[(document.id, aplicado_usd)]`. La última línea aplica lo que reste exacto, para que la nota quede en cero.
  - **Financiada:** la primera línea llena la cuota 0 como hoy. Las demás crean `FinancedInstallmentPart` con su cuenta (`resolve_account`). La suma en USD de las partes debe cuadrar con la inicial con la misma tolerancia.
  - **Reintento** (`attempt_id`): compara el multiconjunto de `(method, currency, amount)` de los recibos (o de la cuota 0 y sus partes) con `payments`, sin importar el orden.

- [ ] **Step 1: Pruebas que fallan** en `smoke_operations.py`:
  - venta de $100 sin IVA, pagos `[{"method": "Efectivo USD", "amount": 51.5}, {"method": "Pago móvil", "amount": <50 × tasa>, "bank": "Banesco"}]` con `igtf: true` → 2 recibos, `igtf == 1.50`, la nota sin saldo, y cada recibo en su cuenta;
  - la misma venta con `igtf: false` y `[50 USD, 50×tasa Bs]` → `igtf == 0`;
  - el mismo `attempt_id` con los pagos en orden inverso → misma nota y sin recibos nuevos;
  - pagos que suman 1 céntimo de menos en Bs por redondeo → se acepta y la nota queda en `0.00`;
  - pagos que suman $5 de menos → 422;
  - `igtf: true` sin línea USD → 422;
  - venta financiada con inicial mixta (USD + pago móvil) → cuota 0 cobrada, una parte guardada, y el saldo de cada cuenta sube lo suyo.
- [ ] **Step 2:** Run `smoke_operations.py`. Expected: `FALLA` (422 por el payload nuevo).
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Run `smoke_operations.py`, `smoke_financing.py` y `smoke_commissions.py`, porque las comisiones leen la venta rápida. Expected: sin `FALLA`.
- [ ] **Step 5:** Commit `Venta rápida con varias formas de pago e IGTF opcional`.

### Task 10: Venta rápida con varias formas de pago (pantalla)

**Files:**
- Modify: `frontend/src/app/(client)/facturacion/quick-sale.tsx`
- Modify: `frontend/src/components/tour/steps/billing.ts` (`/facturacion/caja`: paso de formas de pago e IGTF)

**Interfaces:**
- Consumes: payload de la Task 9 (`payments`, `igtf`).

- [ ] **Step 1:** Cambiar el estado de un método a `payments: { method; amount; bank; reference; received }[]`.
  - Botón «Agregar otra forma de pago» (máximo 6) y quitar línea.
  - La última línea se llena sola con lo que falta, según la casilla IGTF, con la misma regla de la Task 9.
  - Mostrar «Falta» o «Sobra» en USD y en Bs.
  - El vuelto solo en líneas de efectivo, con el `received` de esa línea.
  - Casilla «Cobrar IGTF (3 %)» desmarcada y deshabilitada sin líneas USD.
  - El método guardado en `localStorage` es el de la primera línea.
  - Los reintentos guardados en `localStorage` (`PENDING_KEY`) guardan la lista completa.
- [ ] **Step 2:** Run `npx tsc --noEmit -p .`. Expected: sin errores.
- [ ] **Step 3:** En el preview `web` (con rebuild), cobrar una venta con efectivo USD y pago móvil:
  - con y sin IGTF;
  - una venta financiada con inicial mixta;
  - a 375 px las líneas de pago se ven como tarjetas, sin desbordar.
- [ ] **Step 4:** Commit `Pantalla de venta rápida con varias formas de pago`.

### Task 11: Cierre

**Files:**
- Modify: `docs/ESTADO-ACTUAL.md`:
  - en «Pendientes de Ventas financiadas», marcar hecho el punto 6 (inicial mixta) y anotar los depósitos;
  - en «Migraciones recientes», agregar la 0030.

- [ ] **Step 1:** Correr todos los smoke (`operations`, `financing`, `treasury`, `returns`, `commissions`, `purchases`) y las autopruebas (`financing`, `deposits`, `returns`, `exchange_rates`). Expected: todo sin `FALLA`.
- [ ] **Step 2:** Actualizar `ESTADO-ACTUAL.md`.
- [ ] **Step 3:** Commit `Estado actual: depósitos de financiadora y pago mixto`.
