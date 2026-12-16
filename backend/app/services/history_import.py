"""Reconcile immutable opening evidence before creating any operational receivables."""
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal as D
from hashlib import sha256
import json
from uuid import uuid4

from sqlalchemy import any_, delete, select

from app.models import (Customer, DocumentStatus, FinancedInstallment, FinancedSale, FinancedSaleLine,
                        FinancingDepositLine, FinancingProvider, HistoryBatch, HistoryEntry, PaymentAllocation,
                        SalesDocument, SalesDocumentLine)
from app.services.excel_import import key
from app.services.history_validation import financing, first_day, money, sales


async def reconcile(db, tenant, source, cutoff, kind, sheets):
    errors, fresh, duplicates = [], [], []
    groups = (sales if kind == "historicas" else financing)(sheets, cutoff, errors)
    entries = list(await db.scalars(select(HistoryEntry).where(HistoryEntry.tenant_id == tenant.id)))
    existing = {(e.kind, e.external_id): e for e in entries if e.source == source}
    active_cut = await db.scalar(select(HistoryBatch.cutoff).where(
        HistoryBatch.tenant_id == tenant.id, HistoryBatch.reversed_at.is_(None)))
    if active_cut and active_cut != cutoff:
        errors.append(f"El corte de esta empresa es {active_cut}.")
    openings = defaultdict(list)
    for document, customer, amount in await db.execute(
        select(SalesDocument, Customer.name, SalesDocumentLine.unit_price)
        .join(Customer, Customer.id == SalesDocument.customer_id)
        .join(SalesDocumentLine, SalesDocumentLine.document_id == SalesDocument.id)
        .where(SalesDocument.tenant_id == tenant.id, SalesDocument.opening_ref.is_not(None),
               SalesDocument.status == DocumentStatus.CONFIRMED)
    ):
        openings[key(document.opening_ref)].append((document, customer, amount))
    linked = {e.opening_id for e in entries if e.opening_id}
    providers = defaultdict(list)
    for provider in await db.scalars(select(FinancingProvider).where(FinancingProvider.tenant_id == tenant.id)):
        providers[key(provider.name)].append(provider.id)
    orders = {(provider_id, key(ref)) for provider_id, ref in await db.execute(
        select(FinancedSale.provider_id, FinancedSale.provider_ref).where(FinancedSale.tenant_id == tenant.id))}
    deposits = {ref for e in entries if e.source == source for ref in e.data.get("deposits", {})}
    documents = {(key(e.document), key(e.data["Cliente"])) for e in entries if e.kind == kind}
    originals = {e.external_id: e.data for e in entries if e.source == source and e.kind == "historicas"}
    if kind == "historicas":
        originals.update({sid: row for sid, (_, row) in groups.items()})
    adjustments = defaultdict(list)
    for sid, row in originals.items():
        if row["Original"]:
            adjustments[row["Original"]].append((sid, row))
    # Validate cumulative adjustments even when a return arrives in a later batch.
    for sid, changes in adjustments.items():
        original = originals.get(sid)
        if not original or not any(ref in groups for ref, _ in changes) or kind != "historicas":
            continue
        available, returned = Counter(), Counter()
        for line in original["lines"]:
            available[line["SKU"]] += D(line["Cantidad"])
        for ref, change in changes:
            for line in change["lines"]:
                returned[line["SKU"]] += D(line["Cantidad"])
        value = sum(D(row["total"]) for _, row in changes)
        cancel = any(row["Estado"] == "ANULACION" for _, row in changes)
        if (returned - available or value > D(original["total"])
                or (cancel and (len(changes) != 1 or value != D(original["total"]) or returned != available))
                or D(original["SaldoUSD"]) > D(original["TotalUSD"]) - sum(D(row["TotalUSD"]) for _, row in changes)
                or ("financiadas", sid) in existing):
            location = next(groups[ref][0] for ref, _ in changes if ref in groups)
            errors.append(f"{location}: ajusta las cantidades, importes o financiación vinculados a {sid}.")
    currencies, net = defaultdict(D), defaultdict(D)
    pending = D(0)
    seen_deposits = set()
    for sid, (where, data) in groups.items():
        old = existing.get((kind, sid))
        if old:
            if data != old.data:
                errors.append(f"{where}: {sid} ya existe con otros datos. Revierte el lote antes de corregirlo.")
            else:
                duplicates.append(sid)
            continue
        doc = key(data["Documento"])
        identity = (doc, key(data["Cliente"]))
        if not all(identity) or identity in documents:
            errors.append(f"{where}: documento y cliente duplicados o inválidos.")
        documents.add(identity)
        balance = D(data["SaldoUSD"])
        opening_id = provider_id = None
        matches = openings[doc]
        if kind == "historicas":
            if data["Financiada"] == "SI" and not tenant.permits_financing:
                errors.append(f"{where}: el plan no permite financiación.")
            if data["Estado"] != "VENTA":
                original = originals.get(data["Original"])
                if (not original or original["Estado"] != "VENTA" or original["Cliente"] != data["Cliente"]
                        or original["Moneda"] != data["Moneda"] or original["Fecha"] > data["Fecha"]):
                    errors.append(f"{where}: venta original incompatible.")
                elif (original["Financiada"] == "SI" or D(original["SaldoUSD"])) and ("historicas", data["Original"]) in existing:
                    errors.append(f"{where}: revierte el lote original y concilia el ajuste junto con la venta.")
            elif data["Financiada"] == "NO" and balance:
                if (len(matches) != 1 or key(matches[0][1]) != identity[1] or matches[0][2] != balance
                        or matches[0][0].doc_date > cutoff or matches[0][0].id in linked):
                    errors.append(f"{where}: falta un saldo de apertura único con el mismo documento, cliente e importe USD.")
                else:
                    opening_id = matches[0][0].id
                    linked.add(opening_id)
            if matches and not opening_id:
                errors.append(f"{where}: conflicto con Saldos de apertura. Revisa la deuda antes de importar.")
            currencies[data["Moneda"]] += D(data["total"]) * (1 if data["Estado"] == "VENTA" else -1)
        else:
            original = originals.get(sid)
            if date.fromisoformat(data["Fecha"]) >= first_day(cutoff) and not original:
                errors.append(f"{where}: importa primero la venta histórica {sid}.")
            if original and adjustments[sid]:
                # Compare the contract to the remaining principal and cost after returns.
                original = dict(original)
                for field in ("TotalUSD", "CostoUSD"):
                    original[field] = D(original[field]) - sum(D(r[field]) for _, r in adjustments[sid])
            if original and (original["Financiada"] != "SI" or original["Estado"] != "VENTA"
                    or any(original[k] != data[k] for k in ("Documento", "Cliente", "Fecha"))
                    or any(D(original[k]) != D(data[k]) for k in ("TotalUSD", "CostoUSD", "Tasa", "SaldoUSD"))):
                errors.append(f"{where}: condiciones distintas de la venta histórica.")
            if matches:
                errors.append(f"{where}: ya existe una deuda en Saldos para este documento.")
            ids = providers[key(data["Financiadora"])]
            if len(ids) != 1:
                errors.append(f"{where}: configura una financiadora única con ese nombre.")
            else:
                provider_id = ids[0]
                order = (provider_id, key(data["Orden"]))
                if order in orders:
                    errors.append(f"{where}: orden repetida para la financiadora.")
                orders.add(order)
            for ref, dep in data["deposits"].items():
                if ref in deposits:
                    errors.append(f"{where}: depósito {ref} ya importado. Carga todas sus cuotas juntas.")
                if ref not in seen_deposits:
                    net[dep["Moneda"]] += D(dep["Neto"])
                    seen_deposits.add(ref)
            for q in data["quotas"]:
                if q["FechaCobro"] and not q["Deposito"] and q["Moneda"] and q["Cobrado"]:
                    net[q["Moneda"]] += D(q["Cobrado"])
            currencies["USD"] += D(data["TotalUSD"])
        pending += balance
        fresh.append((sid, data, opening_id, provider_id))
    summary = {"count": len(fresh), "duplicates": len(duplicates), "duplicate_ids": duplicates[:20],
               "totals": {k: str(v) for k, v in currencies.items()}, "net": {k: str(v) for k, v in net.items()},
               "pending": str(pending), "deposits": len(seen_deposits)}
    return fresh, summary, errors[:100]


def fingerprint(tenant, kind, source, cutoff, digest, fresh):
    state = [tenant.id, kind, source, cutoff, digest, [(sid, op, provider) for sid, _, op, provider in fresh]]
    return sha256(json.dumps(state, default=str).encode()).hexdigest()


async def save(db, tenant, user, source, cutoff, kind, digest, fresh, summary):
    batch = HistoryBatch(id=uuid4(), tenant_id=tenant.id, kind=kind, source=source, cutoff=cutoff,
                         digest=digest, author=user.id, summary=summary)
    db.add(batch)
    await db.flush()
    records, children = [], []
    for sid, data, opening, provider in fresh:
        issued = date.fromisoformat(data["Fecha"])
        sale_id = None
        if provider:
            sale_id = uuid4()
            rate = D(data["Tasa"])
            db.add(FinancedSale(id=sale_id, tenant_id=tenant.id, provider_id=provider, reference=data["Documento"],
                                customer_name=data["Cliente"], provider_ref=data["Orden"], sale_date=issued,
                                level=data["Nivel"], base_rate=rate, commission_pct=D(data["ComisionPct"]),
                                commission_base_usd=D(data["BaseUSD"])))
            children.append(FinancedSaleLine(sale_id=sale_id, product_name="Apertura · " + data["Documento"],
                                             quantity=1, unit_price=D(data["TotalUSD"]), unit_cost=D(data["CostoUSD"])))
            for q in data["quotas"]:
                amount = D(q["ImporteUSD"])
                item = FinancedInstallment(sale_id=sale_id, number=int(q["Numero"]), amount_usd=amount,
                                           amount_bs=money(amount * rate), due_date=date.fromisoformat(q["Vencimiento"]))
                if q["FechaCobro"]:
                    item.paid_date = date.fromisoformat(q["FechaCobro"])
                    item.historical_rate = D(q["TasaCobro"])
                    item.currency, item.paid_amount = q["Moneda"], D(q["Cobrado"])
                    factor = item.historical_rate if item.currency == "USD" else D(1)
                    item.paid_bs = money(item.paid_amount * factor)
                    if q["Deposito"]:
                        item.historical_withheld_bs = money(D(q["Retenido"] or 0) * factor)
                    item.reference, item.payment_method = q["Referencia"], "Migración"
                children.append(item)
        records.append(HistoryEntry(tenant_id=tenant.id, batch_id=batch.id, source=source, kind=kind,
                                    external_id=sid, document=data["Documento"], sale_date=issued,
                                    data=data, opening_id=opening, financed_id=sale_id))
    await db.flush()
    db.add_all(records + children)
    await db.flush()
    return batch.id


async def reverse(db, tenant, user, batch_id):
    batch = await db.scalar(select(HistoryBatch).where(HistoryBatch.tenant_id == tenant.id, HistoryBatch.id == batch_id))
    if not batch or batch.reversed_at:
        raise ValueError("Lote inexistente o ya revertido.")
    entries = list(await db.scalars(select(HistoryEntry).where(
        HistoryEntry.tenant_id == tenant.id, HistoryEntry.source == batch.source)))
    own = [e for e in entries if e.batch_id == batch.id]
    ids = {e.external_id for e in own}
    if batch.kind == "historicas" and any(e.batch_id != batch.id and
            (e.external_id in ids or e.data.get("Original") in ids) for e in entries):
        raise ValueError("Revierte primero los lotes vinculados de financiación o ajustes.")
    opening = [e.opening_id for e in own if e.opening_id]
    financed = [e.financed_id for e in own if e.financed_id]
    if opening and await db.scalar(select(PaymentAllocation.payment_id).where(PaymentAllocation.document_id == any_(opening))):
        raise ValueError("Hay cobros aplicados al saldo de apertura.")
    if financed and (await db.scalar(select(FinancedInstallment.id).where(
            FinancedInstallment.sale_id == any_(financed), FinancedInstallment.historical_rate.is_(None),
            FinancedInstallment.paid_date.is_not(None))) or await db.scalar(select(FinancingDepositLine.id).where(
                FinancingDepositLine.sale_id == any_(financed))) or await db.scalar(select(SalesDocument.id).where(
                    SalesDocument.financed_sale_id == any_(financed)))):
        raise ValueError("El lote tiene cobros, documentos o depósitos dependientes.")
    await db.execute(delete(HistoryEntry).where(HistoryEntry.tenant_id == tenant.id, HistoryEntry.batch_id == batch.id))
    if financed:
        await db.execute(delete(FinancedSale).where(FinancedSale.tenant_id == tenant.id, FinancedSale.id == any_(financed)))
    batch.reversed_at, batch.reversed_by = datetime.now(UTC), user.id
