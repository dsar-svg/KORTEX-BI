"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Fragment, useEffect, useMemo, useState, type FormEvent } from "react";
import { Metric } from "@/components/kpi-cards/metric";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DocumentActions } from "@/components/ui/document-actions";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { api, purchasesPath } from "@/lib/api";
import { type Printable } from "@/lib/printable";
import { businessDate, cn, localDate, money, number } from "@/lib/utils";

export type View = "resumen" | "documentos" | "por-pagar" | "pagos";
type Totals = { subtotal: number; tax: number; total: number; total_bs: number };
type PurchaseRow = Totals & { id: string; number: string; status: "draft" | "confirmed" | "cancelled"; supplier: string; doc_date: string; due_date: string | null; payment_method: "cash" | "credit" };
type Supplier = { id: string; name: string; tax_id: string | null; credit_days: number; is_active: boolean; balance: number; overdue: number };
type Product = { id: string; sku: string; name: string; tax_rate: number; unit_cost?: number; on_hand: number; stock: Record<string, number> };
type Named = { id: string; name: string };
type OpenRow = { id: string; number: string; supplier_id: string; supplier: string; doc_date: string; due_date: string; payment_method: "cash" | "credit"; total: number; paid: number; balance: number; days_overdue: number; bucket: string };
type Summary = { buckets: string[]; customers: { customer_id: string; customer: string; balance: number; invoices: number; [key: string]: number | string }[]; totals: Record<string, number>; purchases: OpenRow[]; month_paid: { amount_usd: number; count: number } };
type PaymentRow = { id: string; number: string; supplier: string; supplier_id: string; source_purchase_id: string | null; version: number; paid_date: string; currency: "USD" | "VES"; amount: number; exchange_rate: number; amount_usd: number; method: string; reference: string | null; bank: string | null; is_cancelled: boolean; editable: boolean; unapplied: number; applied: string };
type PaymentDetail = Omit<PaymentRow, "applied" | "editable"> & { notes: string | null; created_at: string; edit_deadline: string; editable: boolean; allocations: { purchase_id: string; number: string; amount_usd: number }[] };
type PurchaseDetail = PurchaseRow & { supplier_id: string; warehouse: Named; supplier_ref: string | null; rate_source: "bcv" | "custom"; exchange_rate: number; payment_currency: "USD" | "VES"; notes: string | null; payment_id: string | null; lines: { product_id: string; sku: string; description: string; quantity: number; unit_price: number; tax_rate: number }[] };

const methods = ["Efectivo USD", "Zelle", "Pago móvil", "Transferencia Bs", "Punto de venta", "Efectivo Bs", "Otro"];
const bankMethods = new Set(["Pago móvil", "Transferencia Bs", "Punto de venta", "Zelle"]);
const banksVe = ["Banesco", "Mercantil", "Banco de Venezuela", "BBVA Provincial", "BNC", "Bancamiga", "Banco del Tesoro", "Bicentenario", "Banco Exterior", "Venezolano de Crédito", "Banplus", "Bancaribe"];
const statusLabel = { draft: "Borrador", confirmed: "Confirmada", cancelled: "Anulada" } as const;
const statusTone = { draft: "bg-amber-soft text-[#92400e]", confirmed: "bg-teal-soft text-[#005049]", cancelled: "bg-slate-100 text-muted" } as const;
const bs = (value: unknown) => `Bs ${number(value, 2)}`;
const unitPrice = (value: number) => `$${number(value, 4)}`;
const qtyText = (value: number) => number(value, 4);
const newAttempt = () => (typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2, 12)}`);

export function PurchasesPage({ view }: { view: View }) {
  const router = useRouter();
  const { tenant } = useSession();
  const [suppliers, setSuppliers] = useState<Supplier[]>();
  const [products, setProducts] = useState<Product[]>([]);
  const [warehouses, setWarehouses] = useState<Named[]>([]);
  const [summary, setSummary] = useState<Summary>();
  const [purchases, setPurchases] = useState<PurchaseRow[]>([]);
  const [payments, setPayments] = useState<PaymentRow[]>([]);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [version, setVersion] = useState(0);
  const [openDoc, setOpenDocState] = useState<string | null>(null);
  const [openPayment, setOpenPaymentState] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [editingDoc, setEditingDoc] = useState<PurchaseDetail | null>(null);
  const [paying, setPaying] = useState(false);
  const reload = () => setVersion((value) => value + 1);
  const setOpenDoc = (id: string | null) => {
    setOpenDocState(id); setCreating(false); setEditingDoc(null);
    const url = id ? `${purchasesPath}/documentos?doc=${id}` : `${purchasesPath}/documentos`;
    if (view === "documentos" && url !== window.location.pathname + window.location.search) window.history.pushState(null, "", url);
  };
  const setOpenPayment = (id: string | null) => {
    setOpenPaymentState(id); setPaying(false);
    const url = id ? `${purchasesPath}/pagos?pago=${id}` : `${purchasesPath}/pagos`;
    if (view === "pagos" && url !== window.location.pathname + window.location.search) window.history.pushState(null, "", url);
  };
  useEffect(() => {
    const sync = () => {
      const params = new URLSearchParams(window.location.search);
      setOpenDocState(params.get("doc")); setCreating(params.get("nuevo") === "1"); setEditingDoc(null);
      setOpenPaymentState(params.get("pago")); setPaying(params.get("nuevo") === "1");
    };
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    Promise.all([
      api<Supplier[]>("/compras/proveedores", { signal }),
      api<Summary>("/compras/por-pagar/resumen", { signal }),
      api<PurchaseRow[]>("/compras/documentos", { signal }),
      api<PaymentRow[]>("/compras/por-pagar/pagos", { signal }),
      api<Product[]>("/compras/catalogo/productos", { signal }).catch((reason: Error) => { setError(reason.message); return [] as Product[]; }),
      api<Named[]>("/compras/catalogo/almacenes", { signal }).catch((reason: Error) => { setError(reason.message); return [] as Named[]; }),
    ]).then(([sups, sum, docs, pays, prods, stores]) => {
      setSuppliers(sups); setSummary(sum); setPurchases(docs); setPayments(pays); setProducts(prods); setWarehouses(stores); setError("");
    }).catch((reason: Error) => { if (!signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [version]);

  async function cancelPayment(id: string, numberLabel: string) {
    if (!confirm(`¿Anular el pago ${numberLabel}? Las compras que pagaba vuelven a quedar pendientes.`)) return;
    try {
      await api(`/compras/por-pagar/pagos/${id}/anular`, { method: "POST" });
      setSaved(`Pago ${numberLabel} anulado.`); reload();
    } catch (reason) { setError((reason as Error).message); }
  }
  if (!suppliers || !summary) return <main className="workspace">{error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando compras…" />}</main>;
  return <main className="workspace grid gap-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2>{{ resumen: "Resumen de cuentas por pagar", documentos: "Compras a proveedores", "por-pagar": "Compras por pagar", pagos: "Pagos a proveedores" }[view]}</h2>
      {view === "documentos" && !creating && !openDoc && <Button onClick={() => { setEditingDoc(null); setCreating(true); }}><span aria-hidden="true">＋</span> Nueva compra</Button>}
      {view === "pagos" && !paying && !openPayment && <Button onClick={() => setPaying(true)}><span aria-hidden="true">＋</span> Registrar pago</Button>}
    </div>
    {error && <div role="alert" className="notice-error flex flex-wrap items-center justify-between gap-3">{error}<Button variant="outline" onClick={() => { setError(""); reload(); }}>Reintentar</Button></div>}
    {saved && <p role="status" className="notice-ok">{saved}</p>}
    {view === "resumen" && <Overview summary={summary} />}
    {view === "documentos" && <>
      {creating && <PurchaseEditor key={editingDoc?.id ?? "new"} initial={editingDoc ?? undefined} suppliers={suppliers} products={products} warehouses={warehouses}
        onClose={() => { setCreating(false); setEditingDoc(null); }}
        onSaved={(id) => { setCreating(false); setEditingDoc(null); setSaved(editingDoc ? "Borrador actualizado." : "Borrador guardado."); setOpenDoc(id); reload(); }} />}
      {openDoc && !creating && <PurchaseViewer key={openDoc} id={openDoc} company={tenant?.company_name ?? ""} onEdit={(doc) => { setEditingDoc(doc); setCreating(true); }}
        onClose={() => setOpenDoc(null)} onChanged={(message) => { setSaved(message); reload(); }} onError={setError} />}
      <Card className="grid gap-3"><h2>Historial de compras</h2>
        {purchases.length ? <div className="overflow-x-auto"><table className="data-table">
          <thead><tr><th>Número</th><th>Fecha</th><th>Proveedor</th><th>Pago</th><th>Estado</th><th className="text-right">Total USD</th><th className="text-right">Total Bs</th></tr></thead>
          <tbody>{purchases.map((row) => <tr key={row.id} className={cn(openDoc === row.id && "bg-brand-soft")}>
            <td><button type="button" className="whitespace-nowrap font-semibold text-primary hover:underline" onClick={() => setOpenDoc(row.id)}>{row.number}</button></td>
            <td className="whitespace-nowrap">{localDate(row.doc_date)}</td><td>{row.supplier}</td>
            <td>{row.payment_method === "cash" ? "Contado" : "Crédito"}</td>
            <td><span className={cn("rounded-full px-2 py-0.5 text-xs font-semibold", statusTone[row.status])}>{statusLabel[row.status]}</span></td>
            <td className="text-right">{money(row.total)}</td><td className="text-right whitespace-nowrap">{bs(row.total_bs)}</td>
          </tr>)}</tbody></table></div> : <p className="empty">Todavía no hay compras. Registra la primera para sumar inventario y controlar lo que debes.</p>}
      </Card>
    </>}
    {view === "por-pagar" && <OpenPurchases rows={summary.purchases} onNew={(row) => router.push(`${purchasesPath}/pagos?nuevo=1&proveedor=${row.supplier_id}&compra=${row.id}`)}
      onApplied={(message) => { setSaved(message); reload(); }} onError={setError} />}
    {view === "pagos" && <>
      {paying && <PaymentForm suppliers={suppliers} open={summary.purchases} editId={openPayment} onClose={() => { setPaying(false); setOpenPayment(null); }}
        onSaved={(message, id) => { setSaved(message); setPaying(false); setOpenPayment(id); reload(); }} />}
      {openPayment && !paying && <PaymentViewer key={openPayment} id={openPayment} version={version} company={tenant?.company_name ?? ""} onClose={() => setOpenPayment(null)}
        onEdit={() => setPaying(true)} onCancel={cancelPayment} />}
      <Card className="grid gap-3"><h2>Pagos registrados</h2>
        {payments.length ? <div className="overflow-x-auto"><table className="data-table">
          <thead><tr><th>Recibo</th><th>Fecha</th><th>Proveedor</th><th>Método</th><th className="text-right">Monto</th><th className="text-right">USD</th><th>Aplicado</th></tr></thead>
          <tbody>{payments.map((row) => <tr key={row.id} className={cn(openPayment === row.id && "bg-brand-soft", row.is_cancelled && "opacity-60")}>
            <td><button type="button" className="whitespace-nowrap font-semibold text-primary hover:underline" onClick={() => { setPaying(false); setOpenPayment(row.id); }}>{row.number}</button></td>
            <td className="whitespace-nowrap">{localDate(row.paid_date)}</td><td>{row.supplier}</td>
            <td>{[row.method, row.bank].filter(Boolean).join(" · ")}{row.unapplied > 0.004 && <small className="block text-teal">A favor: {money(row.unapplied)}</small>}</td>
            <td className="text-right whitespace-nowrap">{row.currency === "USD" ? money(row.amount) : bs(row.amount)}</td>
            <td className="text-right">{money(row.amount_usd)}</td><td className="text-xs">{row.applied}</td>
          </tr>)}</tbody></table></div> : <p className="empty">Todavía no hay pagos registrados.</p>}
      </Card>
    </>}
  </main>;
}

function Overview({ summary }: { summary: Summary }) {
  const overdue = summary.totals.balance - (summary.totals[summary.buckets[0]] ?? 0);
  return <>
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Metric label="Por pagar" value={money(summary.totals.balance)} detail={`${summary.purchases.length} ${summary.purchases.length === 1 ? "compra pendiente" : "compras pendientes"}`} icon="wallet-money" />
      <Metric label="Vencido" value={money(overdue)} detail={summary.totals.balance ? `${number(100 * overdue / summary.totals.balance, 1)}% del total` : "Nada vencido"} icon="alarm" tone={overdue > 0 ? "red" : "teal"} />
      <Metric label="Por vencer" value={money(summary.totals[summary.buckets[0]] ?? 0)} detail="Dentro del plazo" icon="clock-circle" tone="teal" />
      <Metric label="Pagado este mes" value={money(summary.month_paid.amount_usd)} detail={`${summary.month_paid.count} ${summary.month_paid.count === 1 ? "pago" : "pagos"}`} icon="check-circle" tone="amber" />
    </div>
    <Card className="grid gap-3"><h2>Antigüedad por proveedor</h2>
      {summary.customers.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Proveedor</th><th className="text-right">Compras</th>{summary.buckets.map((name) => <th key={name} className="text-right">{name}</th>)}<th className="text-right">Total</th></tr></thead>
        <tbody>{summary.customers.map((row) => <tr key={row.customer_id}>
          <td><Link className="font-semibold text-primary hover:underline" href={`${purchasesPath}/proveedores?proveedor=${row.customer_id}`}>{row.customer}</Link></td>
          <td className="text-right">{row.invoices}</td>
          {summary.buckets.map((name, index) => <td key={name} className={cn("text-right", index > 0 && Number(row[name]) > 0 && "text-crimson")}>{Number(row[name]) ? money(row[name]) : "—"}</td>)}
          <td className="text-right font-semibold">{money(row.balance)}</td></tr>)}</tbody>
      </table></div> : <p className="empty">No debes ninguna compra a crédito.</p>}
    </Card>
  </>;
}

function OpenPurchases({ rows, onNew, onApplied, onError }: {
  rows: OpenRow[]; onNew: (row: OpenRow) => void; onApplied: (message: string) => void; onError: (message: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [applying, setApplying] = useState<string | null>(null);
  const visible = rows.filter((row) => `${row.number} ${row.supplier}`.toLowerCase().includes(query.trim().toLowerCase()));
  return <Card className="grid gap-3">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-sm text-muted">{visible.length} compras · saldo {money(visible.reduce((sum, row) => sum + row.balance, 0))}</p>
      <input className="field max-w-64" aria-label="Buscar compra o proveedor" placeholder="Buscar compra o proveedor" value={query} onChange={(event) => setQuery(event.target.value)} />
    </div>
    {visible.length ? <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Compra</th><th>Proveedor</th><th className="max-md:hidden">Vence</th><th className="text-right max-md:hidden">Total</th><th className="text-right max-md:hidden">Abonado</th><th className="text-right">Saldo</th><th><span className="sr-only">Acción</span></th></tr></thead>
      <tbody>{visible.map((row) => <Fragment key={row.id}><tr>
        <td><Link className="font-semibold text-primary hover:underline" href={`${purchasesPath}/documentos?doc=${row.id}`}>{row.number}</Link>
          {row.days_overdue > 0 && <small className="block text-crimson">{row.days_overdue} días vencida</small>}</td>
        <td><Link className="hover:underline" href={`${purchasesPath}/proveedores?proveedor=${row.supplier_id}`}>{row.supplier}</Link></td>
        <td className="max-md:hidden">{localDate(row.due_date)}</td><td className="text-right max-md:hidden">{money(row.total)}</td>
        <td className="text-right max-md:hidden">{row.paid ? money(row.paid) : "—"}</td><td className="text-right font-semibold">{money(row.balance)}</td>
        <td><Button variant={applying === row.id ? "default" : "outline"} onClick={() => setApplying(applying === row.id ? null : row.id)}>Aplicar pago</Button></td>
      </tr>{applying === row.id && <tr><td colSpan={7} className="bg-canvas"><ApplyPanel row={row} onNew={() => onNew(row)} onError={onError}
        onDone={(message) => { setApplying(null); onApplied(message); }} /></td></tr>}</Fragment>)}</tbody>
    </table></div> : <p className="empty">No hay compras pendientes de pago.</p>}
  </Card>;
}

function ApplyPanel({ row, onNew, onDone, onError }: {
  row: OpenRow; onNew: () => void; onDone: (message: string) => void; onError: (message: string) => void;
}) {
  const [available, setAvailable] = useState<PaymentRow[]>([]);
  useEffect(() => {
    api<PaymentRow[]>(`/compras/por-pagar/pagos?supplier_id=${row.supplier_id}`)
      .then((items) => setAvailable(items.filter((item) => !item.is_cancelled && item.unapplied > 0.004)))
      .catch((reason: Error) => onError(reason.message));
  }, [row.supplier_id]);
  const [amounts, setAmounts] = useState<Record<string, string>>(() => Object.fromEntries(available.map((item) => [item.id, String(Math.round(Math.min(item.unapplied, row.balance) * 100) / 100)])));
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(newAttempt);
  async function apply(item: PaymentRow) {
    const value = Math.round(Number(amounts[item.id]) * 100) / 100;
    if (!(value > 0) || value > Math.min(item.unapplied, row.balance) + 0.0001) { onError(`El monto debe ser mayor que 0 y hasta ${money(Math.min(item.unapplied, row.balance))}.`); return; }
    setBusy(true);
    try {
      await api(`/compras/por-pagar/pagos/${item.id}/aplicar`, { method: "POST", body: JSON.stringify({ purchase_id: row.id, amount_usd: value, attempt_id: attempt }) });
      onDone(`Se aplicaron ${money(value)} del pago ${item.number} a ${row.number}.`);
    } catch (reason) { onError((reason as Error).message); } finally { setBusy(false); }
  }
  return <div className="grid gap-3 p-2">
    <p className="text-sm font-semibold">Anticipos a favor de {row.supplier} para {row.number} (saldo {money(row.balance)})</p>
    {available.length ? available.map((item) => <div key={item.id} className="flex flex-wrap items-end gap-3">
      <span className="min-w-48 text-sm"><strong>{item.number}</strong> · {localDate(item.paid_date)} · disponible {money(item.unapplied)}</span>
      <label className="field-label">Aplicar USD<input className="field w-32" type="number" min="0.01" step="0.01" value={amounts[item.id]} onChange={(event) => { setAmounts({ ...amounts, [item.id]: event.target.value }); setAttempt(newAttempt()); }} /></label>
      <Button disabled={busy} onClick={() => apply(item)}>Aplicar</Button>
    </div>) : <p className="text-sm text-muted">Este proveedor no tiene anticipos sin aplicar.</p>}
    <Button variant="outline" className="justify-self-start" onClick={onNew}>Registrar un pago nuevo</Button>
  </div>;
}

function PurchaseViewer({ id, company, onEdit, onClose, onChanged, onError }: {
  id: string; company: string; onEdit: (doc: PurchaseDetail) => void; onClose: () => void; onChanged: (message: string) => void; onError: (message: string) => void;
}) {
  const [doc, setDoc] = useState<PurchaseDetail>();
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api<PurchaseDetail>(`/compras/documentos/${id}`, { signal: controller.signal }).then(setDoc).catch((reason: Error) => onError(reason.message));
    return () => controller.abort();
  }, [id]);
  async function act(action: "confirmar" | "anular") {
    if (action === "anular" && !confirm(`¿Anular ${doc?.number}? La mercancía sale del inventario y se liberan sus abonos.`)) return;
    setBusy(true);
    try {
      await api(`/compras/documentos/${id}/${action}`, { method: "POST" });
      onChanged(action === "confirmar" ? `${doc?.number} confirmada: inventario actualizado.` : `${doc?.number} anulada.`);
      const fresh = await api<PurchaseDetail>(`/compras/documentos/${id}`);
      setDoc(fresh);
    } catch (reason) { onError((reason as Error).message); } finally { setBusy(false); }
  }
  if (!doc || doc.id !== id) return <KortexSpinner label="Cargando compra…" />;
  return <Card className="grid gap-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><p className="text-xs font-semibold uppercase tracking-wide text-muted">Compra a proveedor · sin validez fiscal</p>
        <h2>{doc.number} <span className={cn("ml-2 rounded-full px-2 py-0.5 align-middle text-xs font-semibold", statusTone[doc.status])}>{statusLabel[doc.status]}</span></h2>
        <p className="text-sm text-muted">{localDate(doc.doc_date)}{doc.due_date ? ` · vence ${localDate(doc.due_date)}` : ""} · {doc.warehouse.name}{doc.supplier_ref ? ` · Factura prov.: ${doc.supplier_ref}` : ""}</p></div>
      <div className="flex flex-wrap gap-2">
        {doc.status === "draft" && <Button variant="outline" disabled={busy} onClick={() => onEdit(doc)}>Editar</Button>}
        {doc.status === "draft" && <Button disabled={busy} onClick={() => act("confirmar")}>Confirmar y sumar inventario</Button>}
        <DocumentActions doc={() => purchasePrintable(doc, company)} filename={doc.number} excelPath="/compras/exportar" />
        {doc.status !== "cancelled" && <Button variant="ghost" className="text-crimson" disabled={busy} onClick={() => act("anular")}>Anular</Button>}
        <Button variant="outline" onClick={onClose}>Cerrar</Button>
      </div>
    </div>
    <div className="grid gap-3 sm:grid-cols-3">
      <div className="rounded-xl bg-canvas p-3 text-sm"><p className="text-xs text-muted">Proveedor</p><strong>{doc.supplier}</strong></div>
      <div className="rounded-xl bg-canvas p-3 text-sm"><p className="text-xs text-muted">Condición</p><strong>{doc.payment_method === "cash" ? `Contado (${doc.payment_currency})` : "Crédito"}</strong>
        <p>Tasa {doc.rate_source === "bcv" ? "BCV" : "personalizada"}: {number(doc.exchange_rate, 4)} Bs/USD</p></div>
      <div className="rounded-xl bg-canvas p-3 text-sm"><p className="text-xs text-muted">Pago automático</p>{doc.payment_id ? <Link className="text-primary hover:underline" href={`${purchasesPath}/pagos?pago=${doc.payment_id}`}>Ver pago de contado</Link> : <span className="text-muted">—</span>}</div>
    </div>
    <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>SKU</th><th>Descripción</th><th className="text-right">Cantidad</th><th className="text-right">Costo USD</th><th className="text-right">IVA</th><th className="text-right">Importe</th></tr></thead>
      <tbody>{doc.lines.map((line, index) => <tr key={index}><td className="font-mono text-xs">{line.sku}</td><td>{line.description}</td>
        <td className="text-right">{qtyText(line.quantity)}</td><td className="text-right">{unitPrice(line.unit_price)}</td>
        <td className="text-right">{number(line.tax_rate, 3)}%</td><td className="text-right">{money(line.quantity * line.unit_price)}</td></tr>)}</tbody>
    </table></div>
    <dl className="ml-auto grid w-full max-w-64 gap-1 text-sm">
      <div className="flex justify-between"><dt className="text-muted">Subtotal</dt><dd>{money(doc.subtotal)}</dd></div>
      <div className="flex justify-between"><dt className="text-muted">IVA</dt><dd>{money(doc.tax)}</dd></div>
      <div className="flex justify-between border-t border-line pt-1 text-base font-semibold"><dt>Total USD</dt><dd>{money(doc.total)}</dd></div>
      <div className="flex justify-between font-semibold text-primary"><dt>Total Bs</dt><dd>{bs(doc.total_bs)}</dd></div>
    </dl>
    {doc.notes && <p className="text-sm"><strong>Notas:</strong> {doc.notes}</p>}
  </Card>;
}

function purchasePrintable(doc: PurchaseDetail, company: string): Printable {
  return {
    title: "Compra a proveedor", number: doc.number, company, badge: statusLabel[doc.status],
    date: [`Fecha: ${localDate(doc.doc_date)}`, doc.due_date && `Vence: ${localDate(doc.due_date)}`].filter(Boolean).join(" · "),
    blocks: [{ label: "Proveedor", lines: [doc.supplier] }, { label: "Condiciones", lines: [doc.payment_method === "cash" ? `Contado (${doc.payment_currency})` : "Crédito", `Tasa: ${number(doc.exchange_rate, 4)} Bs/USD`] },
      { label: "Almacén", lines: [doc.warehouse.name] }],
    columns: [{ label: "SKU", width: 1.2 }, { label: "Descripción", width: 3.4 }, { label: "Cant.", align: "right", width: 0.8 }, { label: "Costo", align: "right", width: 1.2 }, { label: "IVA", align: "right", width: 0.7 }, { label: "Importe", align: "right", width: 1.3 }],
    rows: doc.lines.map((line) => [line.sku, line.description, qtyText(line.quantity), unitPrice(line.unit_price), `${number(line.tax_rate, 3)}%`, money(line.quantity * line.unit_price)]),
    totals: [{ label: "Subtotal", value: money(doc.subtotal) }, { label: "IVA", value: money(doc.tax) }, { label: "Total USD", value: money(doc.total), strong: true }, { label: "Total Bs", value: bs(doc.total_bs), strong: true }],
    notes: doc.notes ?? undefined, footer: "Documento sin validez fiscal · Generado con KÓRTEX",
  };
}

function PurchaseEditor({ initial, suppliers, products, warehouses, onClose, onSaved }: {
  initial?: PurchaseDetail; suppliers: Supplier[]; products: Product[]; warehouses: Named[]; onClose: () => void; onSaved: (id: string) => void;
}) {
  const [supplierId, setSupplierId] = useState(initial?.supplier_id ?? "");
  const [warehouseId, setWarehouseId] = useState(initial?.warehouse.id ?? warehouses[0]?.id ?? "");
  const [docDate, setDocDate] = useState(initial?.doc_date ?? businessDate());
  const [payment, setPayment] = useState<"cash" | "credit">(initial?.payment_method ?? "credit");
  const [currency, setCurrency] = useState<"USD" | "VES">(initial?.payment_currency ?? "USD");
  const [rateSource, setRateSource] = useState<"bcv" | "custom">(initial?.rate_source ?? "bcv");
  const [customRate, setCustomRate] = useState(initial?.rate_source === "custom" ? String(initial.exchange_rate) : "");
  const [bcv, setBcv] = useState<number | null>(null);
  const [lines, setLines] = useState(initial?.lines ?? []);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api<{ bcv: number | null }>(`/facturacion/tasa?day=${docDate}`, { signal: controller.signal }).then((result) => setBcv(result.bcv)).catch(() => setBcv(null));
    return () => controller.abort();
  }, [docDate]);
  const rate = rateSource === "bcv" ? bcv ?? 0 : Number(customRate) || 0;
  const totals = useMemo(() => {
    const roundHalfUp = (value: number) => Math.round((value + Number.EPSILON * Math.max(1, Math.abs(value))) * 100) / 100;
    const subtotal = roundHalfUp(lines.reduce((sum, line) => sum + line.quantity * line.unit_price, 0));
    const tax = roundHalfUp(lines.reduce((sum, line) => sum + line.quantity * line.unit_price * line.tax_rate / 100, 0));
    const total = subtotal + tax;
    return { subtotal, tax, total, total_bs: roundHalfUp(total * rate) };
  }, [lines, rate]);
  const matches = query.trim().length < 2 ? [] : products.filter((product) => `${product.sku} ${product.name}`.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 8);
  const update = (index: number, patch: Partial<(typeof lines)[number]>) => setLines(lines.map((line, position) => position === index ? { ...line, ...patch } : line));
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!lines.length) { setError("Agrega al menos un producto."); return; }
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      const body = JSON.stringify({ supplier_id: supplierId, warehouse_id: warehouseId, doc_date: docDate, due_date: form.get("due_date") || null,
        supplier_ref: form.get("supplier_ref") || null, rate_source: rateSource, exchange_rate: rateSource === "custom" ? Number(customRate) : null,
        payment_method: payment, payment_currency: currency, notes: form.get("notes") || null,
        lines: lines.map(({ product_id, description, quantity, unit_price, tax_rate }) => ({ product_id, description, quantity, unit_price, tax_rate })) });
      const result = await api<{ id: string }>(initial ? `/compras/documentos/${initial.id}` : "/compras/documentos", { method: initial ? "PUT" : "POST", body });
      onSaved(result.id);
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  return <Card className="grid gap-4">
    <h2>{initial ? `Editar ${initial.number}` : "Nueva compra"}</h2>
    <form className="grid gap-4" onSubmit={submit}>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <label className="field-label">Proveedor<select className="field" required value={supplierId} onChange={(event) => setSupplierId(event.target.value)}>
          <option value="" disabled>Elige un proveedor</option>{suppliers.filter((item) => item.is_active || item.id === supplierId).map((item) => <option key={item.id} value={item.id}>{item.name}{item.tax_id ? ` · ${item.tax_id}` : ""}</option>)}</select>
          <small className="text-xs text-muted">¿Proveedor nuevo? Créalo en <Link className="text-primary underline" href={`${purchasesPath}/proveedores`}>Proveedores</Link>.</small></label>
        <label className="field-label">Almacén<select className="field" value={warehouseId} onChange={(event) => setWarehouseId(event.target.value)}>
          {warehouses.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label className="field-label">Fecha<input className="field" type="date" required value={docDate} onChange={(event) => setDocDate(event.target.value)} /></label>
        <label className="field-label">Factura del proveedor (opcional)<input className="field" name="supplier_ref" maxLength={80} defaultValue={initial?.supplier_ref ?? ""} /></label>
        <label className="field-label">Condición<select className="field" value={payment} onChange={(event) => setPayment(event.target.value as "cash" | "credit")}>
          <option value="credit">Crédito (queda por pagar)</option><option value="cash">Contado (registra el pago)</option></select></label>
        {payment === "credit" && <label className="field-label">Vence<input className="field" type="date" name="due_date" min={docDate} defaultValue={initial?.due_date ?? ""} />
          <small className="text-xs text-muted">Vacío: días de crédito del proveedor (o el mismo día).</small></label>}
        {payment === "cash" && <label className="field-label">Moneda del pago<select className="field" value={currency} onChange={(event) => setCurrency(event.target.value as "USD" | "VES")}>
          <option value="USD">USD</option><option value="VES">Bs (a la tasa)</option></select></label>}
        <label className="field-label">Tasa<select className="field" value={rateSource} onChange={(event) => setRateSource(event.target.value as "bcv" | "custom")}>
          <option value="bcv">BCV {bcv ? `(${number(bcv, 4)})` : "(sin publicar)"}</option><option value="custom">Personalizada</option></select></label>
        {rateSource === "custom" && <label className="field-label">Bs por USD<input className="field" type="number" min="0.000001" step="any" required value={customRate} onChange={(event) => setCustomRate(event.target.value)} /></label>}
      </div>
      <fieldset className="grid gap-3 rounded-xl border border-line p-3">
        <legend className="px-2 font-semibold">Productos comprados</legend>
        <div className="relative">
          <label className="field-label">Buscar producto por SKU o nombre<input className="field" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Ej.: NEV-01 o nevera" /></label>
          {matches.length > 0 && <ul className="absolute z-10 mt-1 grid w-full gap-0.5 rounded-xl border border-line bg-white p-1 shadow-lg">
            {matches.map((product) => <li key={product.id}><button type="button" className="flex w-full justify-between gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-canvas"
              onClick={() => { setLines([...lines, { product_id: product.id, sku: product.sku, description: product.name, quantity: 1, unit_price: Number(product.unit_cost ?? 0), tax_rate: product.tax_rate }]); setQuery(""); }}>
              <span><span className="font-mono text-xs">{product.sku}</span> · {product.name}</span><span className="text-muted">Costo actual: {money(product.unit_cost ?? 0)}</span></button></li>)}</ul>}
        </div>
        {lines.length ? <div className="overflow-x-auto"><table className="data-table max-sm:block">
          <thead className="max-sm:hidden"><tr><th>Producto</th><th className="text-right">Cantidad</th><th className="text-right">Costo USD</th><th className="text-right">IVA %</th><th className="text-right">Importe</th><th><span className="sr-only">Quitar</span></th></tr></thead>
          <tbody>{lines.map((line, index) => <tr key={index} className="max-sm:mb-3 max-sm:grid max-sm:grid-cols-2 max-sm:gap-2 max-sm:rounded-xl max-sm:border max-sm:border-line max-sm:p-2 max-sm:[&>td]:border-0 max-sm:[&>td]:p-0">
            <td className="max-sm:col-span-2"><input className="field min-w-48 max-sm:min-w-0 max-sm:w-full" aria-label="Descripción" value={line.description} maxLength={200} onChange={(event) => update(index, { description: event.target.value })} /><small className="text-muted">{line.sku}</small></td>
            <td data-label="Cantidad" className="max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><input className="field w-24 text-right max-sm:w-full" type="number" min="0.0001" step="any" required value={line.quantity} onChange={(event) => update(index, { quantity: Number(event.target.value) })} /></td>
            <td data-label="Costo USD" className="max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><input className="field w-28 text-right max-sm:w-full" type="number" min="0" step="0.0001" required value={line.unit_price} onChange={(event) => update(index, { unit_price: Number(event.target.value) })} /></td>
            <td data-label="IVA %" className="max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><select className="field w-20 max-sm:w-full" value={line.tax_rate} onChange={(event) => update(index, { tax_rate: Number(event.target.value) })}>{[16, 8, 0].map((value) => <option key={value} value={value}>{value}</option>)}</select></td>
            <td className="text-right max-sm:self-center max-sm:text-left max-sm:font-semibold">{money(line.quantity * line.unit_price)}</td>
            <td className="max-sm:text-right"><Button variant="ghost" onClick={() => setLines(lines.filter((_, position) => position !== index))}>Quitar</Button></td>
          </tr>)}</tbody></table></div> : <p className="empty">Busca un producto para agregarlo.</p>}
      </fieldset>
      <label className="field-label">Notas (opcional)<textarea className="field" name="notes" rows={2} maxLength={1000} defaultValue={initial?.notes ?? ""} /></label>
      <dl className="ml-auto grid w-full max-w-64 gap-1 text-sm">
        <div className="flex justify-between"><dt className="text-muted">Subtotal</dt><dd>{money(totals.subtotal)}</dd></div>
        <div className="flex justify-between"><dt className="text-muted">IVA</dt><dd>{money(totals.tax)}</dd></div>
        <div className="flex justify-between border-t border-line pt-1 text-base font-semibold"><dt>Total USD</dt><dd>{money(totals.total)}</dd></div>
        <div className="flex justify-between font-semibold text-primary"><dt>Total Bs</dt><dd>{bs(totals.total_bs)}</dd></div>
      </dl>
      {error && <p role="alert" className="notice-error">{error}</p>}
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button><Button type="submit" disabled={busy || !rate}>{busy ? "Guardando…" : "Guardar borrador"}</Button></div>
    </form>
  </Card>;
}

function PaymentForm({ suppliers, open, editId, onClose, onSaved }: {
  suppliers: Supplier[]; open: OpenRow[]; editId: string | null; onClose: () => void; onSaved: (message: string, id: string) => void;
}) {
  const params = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : new URLSearchParams();
  const requestedPurchase = params.get("compra");
  const [edit, setEdit] = useState<PaymentDetail>();
  const [supplierId, setSupplierId] = useState(params.get("proveedor") ?? "");
  const [currency, setCurrency] = useState<"USD" | "VES">("USD");
  const [method, setMethod] = useState(methods[0]);
  const [rate, setRate] = useState<number | null>(null);
  const [manualAlloc, setManualAlloc] = useState(Boolean(requestedPurchase));
  const [amounts, setAmounts] = useState<Record<string, string>>(() => {
    const target = requestedPurchase ? open.find((row) => row.id === requestedPurchase) : undefined;
    return target ? { [target.id]: String(target.balance) } : {};
  });
  const [attempt] = useState(newAttempt);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api<{ bcv: number | null }>("/facturacion/tasa").then((result) => setRate((prev) => prev ?? result.bcv)).catch(() => {});
  }, []);
  useEffect(() => {
    if (!editId) return;
    api<PaymentDetail>(`/compras/por-pagar/pagos/${editId}`).then((detail) => {
      setEdit(detail); setSupplierId(detail.supplier_id); setCurrency(detail.currency); setMethod(detail.method); setRate(detail.exchange_rate);
      setManualAlloc(true);
      setAmounts(Object.fromEntries(detail.allocations.map((item) => [item.purchase_id, String(item.amount_usd)])));
    }).catch((reason: Error) => setError(reason.message));
  }, [editId]);
  const supplierOpen = open.filter((row) => row.supplier_id === supplierId);
  const settledRows = (edit?.allocations ?? [])
    .filter((item) => !supplierOpen.some((row) => row.id === item.purchase_id))
    .map((item) => ({ id: item.purchase_id, number: item.number, due_date: "", balance: 0 }));
  const allocatable = [...supplierOpen, ...settledRows];
  const maxFor = (row: OpenRow | { id: string; balance: number }) =>
    row.balance + (edit?.allocations.find((item) => item.purchase_id === row.id)?.amount_usd ?? 0);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      const allocations = manualAlloc ? allocatable.filter((row) => Number(amounts[row.id]) > 0).map((row) => ({ purchase_id: row.id, amount_usd: Number(amounts[row.id]) })) : null;
      const body = JSON.stringify({ supplier_id: supplierId, paid_date: form.get("paid_date"), currency, amount: Number(form.get("amount")),
        exchange_rate: rate, method, bank: form.get("bank") || null, reference: form.get("reference") || null, notes: form.get("notes") || null,
        allocations, ...(edit ? {} : { attempt_id: attempt }) });
      const payloadBody = edit ? JSON.stringify({ ...JSON.parse(body), base_version: edit.version }) : body;
      const result = await api<{ id: string; number: string }>(edit ? `/compras/por-pagar/pagos/${edit.id}` : "/compras/por-pagar/pagos", { method: edit ? "PUT" : "POST", body: payloadBody });
      onSaved(edit ? `Pago ${result.number} actualizado.` : `Pago ${result.number} registrado.`, result.id);
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  if (editId && !edit) return <Card>{error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando pago…" />}</Card>;
  return <Card className="grid gap-4">
    <h2>{edit ? `Editar ${edit.number}` : "Registrar pago a proveedor"}</h2>
    <form className="grid gap-4" onSubmit={submit}>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <label className="field-label">Proveedor<select className="field" required value={supplierId} onChange={(event) => { setSupplierId(event.target.value); setAmounts({}); }}>
          <option value="" disabled>Elige un proveedor</option>{suppliers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label className="field-label">Fecha<input className="field" type="date" name="paid_date" required defaultValue={edit?.paid_date ?? businessDate()} /></label>
        <label className="field-label">Moneda<select className="field" value={currency} onChange={(event) => setCurrency(event.target.value as "USD" | "VES")}><option value="USD">USD</option><option value="VES">Bs (VES)</option></select></label>
        <label className="field-label">Monto {currency === "USD" ? "USD" : "Bs"}<input className="field" type="number" name="amount" min="0.01" step="0.01" required defaultValue={edit?.amount ?? ""} /></label>
        <label className="field-label">Tasa Bs/USD<input className="field" type="number" min="0.000001" step="any" required value={rate ?? ""} onChange={(event) => setRate(Number(event.target.value))} /></label>
        <label className="field-label">Forma de pago<select className="field" value={method} onChange={(event) => setMethod(event.target.value)}>{methods.map((item) => <option key={item}>{item}</option>)}</select></label>
        {bankMethods.has(method) && <label className="field-label">Banco<input className="field" name="bank" required maxLength={80} list="bancos-compras" defaultValue={edit?.bank ?? ""} /><datalist id="bancos-compras">{banksVe.map((bank) => <option key={bank} value={bank} />)}</datalist></label>}
        <label className="field-label">Referencia<input className="field" name="reference" maxLength={80} defaultValue={edit?.reference ?? ""} /></label>
      </div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-5" checked={manualAlloc} onChange={(event) => setManualAlloc(event.target.checked)} /> Elegir a qué compras abonar (si no, paga primero la que vence antes)</label>
      {manualAlloc && supplierId && <div className="grid gap-2 rounded-xl border border-line p-3">
        {allocatable.length ? allocatable.map((row) => <label key={row.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span><Link className="font-semibold text-primary" href={`${purchasesPath}/documentos?doc=${row.id}`}>{row.number}</Link>{row.due_date ? ` · vence ${localDate(row.due_date)}` : " · saldada por este pago"} · disponible {money(maxFor(row))}</span>
          <input className="field w-32 text-right" type="number" min="0.01" max={maxFor(row)} step="0.01" value={amounts[row.id] ?? ""} onChange={(event) => setAmounts({ ...amounts, [row.id]: event.target.value })} />
        </label>) : <p className="text-sm text-muted">Este proveedor no tiene compras abiertas; el pago quedará a favor.</p>}
      </div>}
      <label className="field-label">Notas<textarea className="field" name="notes" rows={2} maxLength={500} defaultValue={edit?.notes ?? ""} /></label>
      {error && <p role="alert" className="notice-error">{error}</p>}
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button><Button type="submit" disabled={busy || !rate}>{busy ? "Guardando…" : "Guardar pago"}</Button></div>
    </form>
  </Card>;
}

function PaymentViewer({ id, version, company, onClose, onEdit, onCancel }: {
  id: string; version: number; company: string; onClose: () => void; onEdit: () => void; onCancel: (id: string, number: string) => void;
}) {
  const [detail, setDetail] = useState<PaymentDetail>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<PaymentDetail>(`/compras/por-pagar/pagos/${id}`, { signal: controller.signal }).then(setDetail)
      .catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [id, version]);
  if (!detail || detail.id !== id) return <Card>{error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando pago…" />}</Card>;
  const printable: Printable = {
    title: "Comprobante de pago a proveedor", number: detail.number, company, badge: detail.is_cancelled ? "Anulado" : "Registrado",
    date: `Fecha: ${localDate(detail.paid_date)}`,
    blocks: [{ label: "Proveedor", lines: [detail.supplier] }, { label: "Pago", lines: [[detail.method, detail.bank, detail.reference && `Ref. ${detail.reference}`].filter(Boolean).join(" · "), `${detail.currency === "USD" ? money(detail.amount) : bs(detail.amount)} · Tasa ${number(detail.exchange_rate, 4)}`]}],
    columns: [{ label: "Compra" }, { label: "Abonado USD", align: "right" }],
    rows: detail.allocations.length ? detail.allocations.map((item) => [item.number, money(item.amount_usd)]) : [["A favor del proveedor", money(detail.unapplied)]],
    totals: [{ label: "Total pagado USD", value: money(detail.amount_usd), strong: true }, ...(detail.unapplied > 0 ? [{ label: "Sin aplicar", value: money(detail.unapplied) }] : [])],
    notes: detail.notes ?? undefined,
  };
  return <Card className="grid gap-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2>{detail.number} {detail.is_cancelled && <span className="text-sm text-crimson">(anulado)</span>}</h2><p className="text-sm text-muted">{localDate(detail.paid_date)} · {detail.supplier} · {detail.method}{detail.bank ? ` · ${detail.bank}` : ""}</p></div>
      <div className="flex flex-wrap gap-2">
        {detail.editable && <Button variant="outline" onClick={onEdit}>Editar</Button>}
        <DocumentActions doc={() => printable} filename={detail.number} excelPath="/compras/exportar" />
        {!detail.is_cancelled && !detail.source_purchase_id && <Button variant="ghost" className="text-crimson" onClick={() => onCancel(detail.id, detail.number)}>Anular pago</Button>}
        <Button variant="outline" onClick={onClose}>Cerrar</Button>
      </div>
    </div>
    {detail.allocations.length ? <ul className="grid gap-1 text-sm">{detail.allocations.map((item) => <li key={item.purchase_id}>Aplicado a <Link className="font-semibold text-primary" href={`${purchasesPath}/documentos?doc=${item.purchase_id}`}>{item.number}</Link>: <strong>{money(item.amount_usd)}</strong></li>)}</ul>
      : <p className="text-sm text-muted">Pago a favor del proveedor (sin aplicar: {money(detail.unapplied)}).</p>}
  </Card>;
}
