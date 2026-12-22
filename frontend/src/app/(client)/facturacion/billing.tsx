"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DocumentActions } from "@/components/ui/document-actions";
import type { Printable } from "@/lib/printable";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { GettingStarted } from "../migracion/getting-started";
import { ApiError, api } from "@/lib/api";
import { businessDate, cn, discountText, localDate, money, number } from "@/lib/utils";
import { Customers } from "./customers";
import { ReturnsPanel } from "./returns";
import { emptyTerms, FinancingTermsFields, resolveTerms, termsPayload, type FinancingProvider, type Terms } from "@/components/financing-terms";

type SavedTerms = { level: string | null; down_payment: string | null; installments: number | null; provider_ref: string | null };
const savedTerms = (value?: SavedTerms | null): Terms => value ? { level: value.level ?? "", down: value.down_payment ?? "",
  installments: value.installments ?? 0, provider_ref: value.provider_ref ?? "", below_ok: "" } : emptyTerms;  // una excepción bajo el mínimo se vuelve a confirmar

type Kind = "quote" | "order" | "dispatch" | "invoice";
type Status = "draft" | "confirmed" | "cancelled";
type Payment = "cash" | "credit" | "financed";
type Totals = { gross: number; discount: number; subtotal: number; tax: number; igtf: number; cash_rounding?: number; cash_rounding_bs?: number; total: number; total_bs: number; cost?: number; margin?: number };
type Row = Totals & { id: string; kind: Kind; retail: boolean; number: string; status: Status; customer: string; doc_date: string; payment_method: Payment };
export type Customer = {
  id: string; name: string; tax_id: string | null; phone: string | null; email: string | null; address: string | null; price_list: "retail" | "wholesale";
  contact_name?: string | null; credit_limit?: number | null; credit_days?: number; notes?: string | null; is_active?: boolean;
  balance?: number; overdue?: number; available_credit?: number | null;
};
export type Product = { id: string; sku: string; name: string; price: number; wholesale_price: number | null; tax_rate: number; is_active?: boolean; on_hand: number; stock: Record<string, number> };
// Cliente al mayor paga el precio al mayor si el producto lo tiene; si no, el precio al detal.
export const priceFor = (product: Product, customer?: Customer) =>
  customer?.price_list === "wholesale" && product.wholesale_price != null ? Number(product.wholesale_price) : Number(product.price);
type Named = { id: string; name: string; channel?: "wholesale" | "retail" };
type Line = { product_id: string; sku?: string; description: string; quantity: number; unit_price: number; discount_pct: number; tax_rate: number; unit_cost?: number; source_line_id?: string | null };
type Detail = Omit<Row, "customer"> & {
  customer: Customer; warehouse: Named; due_date: string | null; salesperson: string | null; rate_source: "bcv" | "custom"; exchange_rate: number;
  provider: Named | null; financing_terms: SavedTerms | null; igtf_applies: boolean; notes: string | null; financed_sale_id: string | null; lines: Line[];
  related: { id: string; kind: Kind; number: string; status: Status; relation: "source" | "child" }[];
};
type Catalog = { customers: Customer[]; products: Product[]; warehouses: Named[]; providers: FinancingProvider[]; salespeople: string[] };

const kinds: Record<Kind, { plural: string; single: string; next: Kind[] }> = {
  quote: { plural: "Cotizaciones", single: "Cotización", next: ["order"] },
  order: { plural: "Pedidos", single: "Pedido", next: ["dispatch", "invoice"] },
  dispatch: { plural: "Notas de salida", single: "Nota de salida", next: ["invoice"] },
  invoice: { plural: "Notas de entrega", single: "Nota de entrega", next: [] },
};
const statusLabel: Record<Status, string> = { draft: "Borrador", confirmed: "Confirmado", cancelled: "Anulado" };
const statusTone: Record<Status, string> = { draft: "bg-amber-soft text-[#92400e]", confirmed: "bg-teal-soft text-[#005049]", cancelled: "bg-slate-100 text-muted" };
const newLabel = (kind: Kind) => `${kind === "order" ? "Nuevo" : "Nueva"} ${kinds[kind].single.toLowerCase()}`;
const paymentLabel: Record<Payment, string> = { cash: "Contado", credit: "Crédito", financed: "Financiada" };
const bs = (value: unknown) => `Bs ${number(value, 2)}`;

function preview(lines: Line[], igtf: boolean, rate: number): Totals {
  // «Mitad hacia arriba» como Decimal en el servidor: 1,005 → 1,01 aunque el binario guarde 1,00499…
  const round = (value: number) => Math.round(Number((value * 100).toFixed(6))) / 100;
  const gross = lines.reduce((sum, line) => sum + line.quantity * line.unit_price, 0);
  const net = lines.map((line) => line.quantity * line.unit_price * (1 - line.discount_pct / 100));
  const subtotal = round(net.reduce((sum, value) => sum + value, 0));
  const tax = round(net.reduce((sum, value, index) => sum + value * lines[index].tax_rate / 100, 0));
  const igtfAmount = igtf ? round((subtotal + tax) * 0.03) : 0;
  const total = subtotal + tax + igtfAmount;
  return { gross: round(gross), discount: round(gross) - subtotal, subtotal, tax, igtf: igtfAmount, total, total_bs: round(total * rate) };
}

const retailPath = "/facturacion/detal";
const titleOf = (doc: { kind: Kind; retail: boolean }) => doc.retail ? "Venta al detal" : kinds[doc.kind].single;

export const billingPaths: Record<Kind | "clientes", string> = { quote: "/facturacion", order: "/facturacion/pedidos", dispatch: "/facturacion/salidas",
  invoice: "/facturacion/entregas", clientes: "/facturacion/clientes" };

// retail: las ventas hechas en la caja, que tienen lista y numeración propias (VD) aparte de las notas de entrega.
export function BillingPage({ tab, retail = false }: { tab: Kind | "clientes"; retail?: boolean }) {
  const router = useRouter();
  const [rows, setRows] = useState<Row[]>();
  const [catalog, setCatalog] = useState<Catalog>();
  const [open, setOpenState] = useState<string | "new" | null>(null);
  // El documento abierto vive en la URL (?doc=): se puede compartir y «Atrás» vuelve a la lista.
  const setOpen = (value: string | "new" | null) => {
    setOpenState(value);
    const url = value && value !== "new" ? `${window.location.pathname}?doc=${value}` : window.location.pathname;
    if (url !== window.location.pathname + window.location.search) window.history.pushState(null, "", url);
  };
  const [version, setVersion] = useState(0);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const reload = () => setVersion((value) => value + 1);
  useEffect(() => {
    const sync = () => setOpenState(new URLSearchParams(window.location.search).get("doc"));
    sync();
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    // Sin el módulo de almacén igual se ven los clientes; el editor avisa que faltan productos.
    Promise.all([api<Customer[]>("/facturacion/clientes", { signal }), api<Product[]>("/almacen/productos", { signal }).catch(() => [] as Product[]),
      api<Named[]>("/almacen/almacenes", { signal }).catch(() => [] as Named[]), api<FinancingProvider[]>("/facturacion/financiadoras", { signal }).catch(() => []),
      api<string[]>("/facturacion/vendedores", { signal }).catch(() => [] as string[])])
      .then(([customers, products, warehouses, providers, salespeople]) => setCatalog({ customers, products, warehouses, providers, salespeople }))
      .catch((reason: Error) => { if (!signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [version]);
  useEffect(() => {
    if (tab === "clientes") return;
    const controller = new AbortController();
    setRows(undefined);
    api<Row[]>(`/facturacion/documentos?kind=${tab}${tab === "invoice" ? `&retail=${retail}` : ""}`, { signal: controller.signal }).then(setRows)
      .catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [tab, retail, version]);

  const needle = query.trim().toLowerCase();
  const visible = rows?.filter((row) => `${row.number} ${row.customer} ${paymentLabel[row.payment_method]} ${statusLabel[row.status]}`.toLowerCase().includes(needle));

  return <main className="workspace grid gap-5">
    {tab === "quote" && !open && <GettingStarted />}
    {error && <div role="alert" className="notice-error flex flex-wrap items-center justify-between gap-3">{error}<Button variant="outline" onClick={() => { setError(""); reload(); }}>Reintentar</Button></div>}
    {!catalog ? !error && <KortexSpinner label="Cargando…" />
      : tab === "clientes" ? <Customers customers={catalog.customers} onSaved={reload} />
      : <>
        {open === "new" ? <Editor kind={tab} catalog={catalog} onClose={() => setOpen(null)} onSaved={(id) => { setOpen(id); reload(); }} />
          : open ? <Viewer key={open} id={open} catalog={catalog} version={version} retail={retail} onOpen={(id, kind) => { if (kind && kind !== tab) router.push(`${billingPaths[kind]}?doc=${id}`); else setOpen(id); }} onChanged={reload} onClose={() => setOpen(null)} />
          : retail ? <Button className="justify-self-start" onClick={() => router.push("/facturacion/caja")}><span aria-hidden="true">＋</span> Nueva venta rápida</Button>
          : <Button className="justify-self-start" onClick={() => setOpen("new")}><span aria-hidden="true">＋</span> {newLabel(tab)}</Button>}
        <Card className="grid gap-3"><div className="flex flex-wrap items-start justify-between gap-3"><div><h2>{retail ? "Ventas realizadas" : kinds[tab].plural}</h2>
          {retail && <p className="text-sm text-muted">Lo que se cobró en Venta rápida.</p>}</div>
          {!!rows?.length && <input className="field max-w-64" type="search" aria-label="Buscar documento" placeholder="Buscar número o cliente" value={query} onChange={(event) => setQuery(event.target.value)} />}</div>
          {!rows || !visible ? <KortexSpinner label="Cargando documentos…" /> : visible.length ? <div className="overflow-x-auto"><table className="data-table">
            <thead><tr><th>Número</th><th>Fecha</th><th>Cliente</th><th>Pago</th><th>Estado</th><th className="text-right">Total USD</th><th className="text-right">Total Bs</th></tr></thead>
            <tbody>{visible.map((row) => <tr key={row.id} className={cn(open === row.id && "bg-brand-soft")}>
              <td><button type="button" className="whitespace-nowrap font-semibold text-primary hover:underline" onClick={() => setOpen(row.id)}>{row.number}</button></td>
              <td className="whitespace-nowrap">{localDate(row.doc_date)}</td><td>{row.customer}</td><td>{paymentLabel[row.payment_method]}</td>
              <td><span className={cn("rounded-full px-2 py-0.5 text-xs font-semibold", statusTone[row.status])}>{statusLabel[row.status]}</span></td>
              <td className="text-right">{money(row.total)}</td><td className="text-right whitespace-nowrap">{bs(row.total_bs)}</td>
            </tr>)}</tbody></table></div> : <p className="empty">{rows.length ? "Ningún documento coincide." : <>Todavía no hay {retail ? "ventas al detal" : kinds[tab].plural.toLowerCase()}.</>}</p>}
        </Card>
      </>}
  </main>;
}

function Viewer({ id, catalog, version, retail, onOpen, onChanged, onClose }: {
  id: string; catalog: Catalog; version: number; retail: boolean; onOpen: (id: string, kind?: Kind) => void; onChanged: () => void; onClose: () => void;
}) {
  const router = useRouter();
  const { can_view_margins, tenant } = useSession();
  const [doc, setDoc] = useState<Detail>();
  const [editing, setEditing] = useState(false);
  const [showReturns, setShowReturns] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setEditing(false);
    api<Detail>(`/facturacion/documentos/${id}`, { signal: controller.signal }).then((found) => {
      // Cobros, comisiones y clientes enlazan a Notas de entrega: una venta de caja se abre en su propia sección.
      if (found.kind === "invoice" && found.retail !== retail) router.replace(`${found.retail ? retailPath : billingPaths.invoice}?doc=${id}`);
      else setDoc(found);
    })
      .catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [id, retail, router, version]);
  async function act(path: string, body?: object, open?: Kind) {
    setBusy(true); setError("");
    try {
      const result = await api<{ id: string }>(`/facturacion/documentos/${id}/${path}`, { method: "POST", body: body ? JSON.stringify(body) : undefined });
      onChanged();
      if (open) onOpen(result.id, open);
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  function confirmDocument() {
    // La excepción «inicial bajo el mínimo» se confirma otra vez al concretar la venta, no solo al guardar el borrador.
    const provider = doc?.provider && catalog.providers.find((item) => item.id === doc.provider?.id);
    if (doc && provider && doc.kind === "invoice" && doc.payment_method === "financed" && doc.financing_terms) {
      const terms = savedTerms(doc.financing_terms);
      const resolved = resolveTerms(provider, preview(doc.lines, false, doc.exchange_rate).total, terms);
      const blocking = resolveTerms(provider, preview(doc.lines, false, doc.exchange_rate).total, { ...terms, below_ok: resolved.signature }).problem;
      if (blocking) { setError(`${blocking} Edita la nota antes de confirmarla.`); return; }
      if (resolved.problem && !window.confirm(`La inicial de ${money(resolved.down)} está por debajo del mínimo de ${resolved.level?.name ?? provider.name} (${number(resolved.minPct, 0)} %). ¿Confirmas que ${provider.name} la aprobó?`)) return;
    }
    act("confirmar");
  }
  if (!doc) return error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Cargando documento…" />;
  if (editing) return <Editor kind={doc.kind} catalog={catalog} initial={doc} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); onChanged(); }} />;
  const draft = doc.status === "draft";
  const moves = doc.kind === "dispatch" || (doc.kind === "invoice" && !doc.related.some((item) => item.kind === "dispatch" && item.relation === "source"));
  const nets = netAmounts(doc.lines, doc.subtotal);  // importes de línea que suman exactamente la base imponible
  return <>
  <Card className="print-area grid gap-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">{titleOf(doc)} · sin validez fiscal</p>
        <h2>{doc.number} <span className={cn("ml-2 rounded-full px-2 py-0.5 align-middle text-xs font-semibold", statusTone[doc.status])}>{statusLabel[doc.status]}</span></h2>
        <p className="text-sm text-muted">{localDate(doc.doc_date)}{doc.due_date ? ` · vence ${localDate(doc.due_date)}` : ""} · {doc.warehouse.name}
          {doc.salesperson ? ` · Vendedor: ${doc.salesperson}` : ""}</p>
      </div>
      <div className="flex flex-wrap gap-2 print:hidden">
        {draft && <Button variant="outline" disabled={busy} onClick={() => setEditing(true)}>Editar</Button>}
        {draft && <Button disabled={busy} onClick={confirmDocument}>Confirmar{moves ? " y descontar inventario" : ""}</Button>}
        {doc.status !== "cancelled" && kinds[doc.kind].next.filter((kind) => !doc.related.some((item) => item.relation === "child" && item.kind === kind && item.status !== "cancelled")).map((kind) => <Button key={kind} variant="outline" disabled={busy}
          onClick={() => act("convertir", { kind, rate_source: "bcv" }, kind)}>Crear {kinds[kind].single.toLowerCase()}</Button>)}
        {doc.kind === "invoice" && doc.status === "confirmed" && doc.payment_method !== "financed" && !doc.financed_sale_id && <Button variant="outline" disabled={busy}
          onClick={() => setShowReturns((value) => !value)}>Devoluciones</Button>}
        <DocumentActions doc={() => printable(doc, tenant?.company_name ?? "")} filename={doc.number} />
        {doc.status !== "cancelled" && <Button variant="ghost" className="text-crimson sm:ml-4" disabled={busy}
          onClick={() => { if (confirm(`¿Anular ${doc.number}?${moves && !draft ? " La mercancía vuelve al inventario." : ""}`)) act("anular"); }}>Anular</Button>}
        <Button variant="outline" onClick={onClose}>Cerrar</Button>
      </div>
    </div>
    <div className="grid gap-3 sm:grid-cols-3">
      <div className="rounded-xl bg-canvas p-3 text-sm"><p className="text-xs text-muted">Cliente</p><strong>{doc.customer.name}</strong>
        {doc.customer.tax_id && <p>RIF {doc.customer.tax_id}</p>}{doc.customer.address && <p className="text-muted">{doc.customer.address}</p>}</div>
      <div className="rounded-xl bg-canvas p-3 text-sm"><p className="text-xs text-muted">Pago</p><strong>{paymentLabel[doc.payment_method]}{doc.provider ? ` · ${doc.provider.name}` : ""}</strong>
        {doc.financing_terms && <p>{financingText(doc)}</p>}
        <p>Tasa {doc.rate_source === "bcv" ? "BCV" : "personalizada"}: {number(doc.exchange_rate, 4)} Bs/USD</p>{doc.igtf_applies && <p>Pago en divisas (IGTF 3 %)</p>}</div>
      <div className="rounded-xl bg-canvas p-3 text-sm"><p className="text-xs text-muted">Documentos relacionados</p>
        {doc.related.length ? doc.related.map((item) => <button key={item.id} type="button" className="block text-left text-primary hover:underline print:no-underline"
          onClick={() => onOpen(item.id, item.kind)}>{item.relation === "source" ? "Viene de" : "Generó"} {item.number} ({statusLabel[item.status].toLowerCase()})</button>)
          : <p className="text-muted">Ninguno</p>}
        {doc.financed_sale_id && <a className="mt-1 block text-primary hover:underline" href={`/finanzas/ventas-financiadas?venta=${doc.financed_sale_id}`}>Ver venta financiada</a>}</div>
    </div>
    {error && <p role="alert" className="notice-error">{error}</p>}
    <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>SKU</th><th>Descripción</th><th className="text-right">Cantidad</th><th className="text-right">Precio</th><th className="text-right">Desc.</th>
        <th className="text-right">IVA</th><th className="text-right">Importe</th>{can_view_margins && <th className="text-right print:hidden">Costo</th>}</tr></thead>
      <tbody>{doc.lines.map((line, index) => <tr key={index}>
        <td className="font-mono text-xs">{line.sku}</td><td>{line.description}</td><td className="text-right">{number(line.quantity, line.quantity % 1 ? 2 : 0)}</td>
        <td className="text-right">{money(line.unit_price)}</td><td className="text-right">{line.discount_pct ? discountText(line.discount_pct) : "—"}</td>
        <td className="text-right">{number(line.tax_rate, 0)}%</td><td className="text-right">{money(nets[index])}</td>
        {can_view_margins && <td className="text-right text-muted print:hidden">{money(line.unit_cost)}</td>}
      </tr>)}</tbody></table></div>
    <TotalsBox totals={doc} rate={doc.exchange_rate} margins={can_view_margins} />
    {doc.notes && <p className="text-sm"><strong>Notas:</strong> {doc.notes}</p>}
  </Card>
  {showReturns && doc.kind === "invoice" && doc.status === "confirmed" && doc.payment_method !== "financed" && !doc.financed_sale_id && <ReturnsPanel doc={doc} canViewMargins={can_view_margins} onChanged={onChanged} />}
  </>;
}

// Importes netos de presentación con la misma aritmética entera del carrito (escala 10¹³ y mitad hacia
// arriba en BigInt): redondeo acumulado y residual repartido para que las líneas sumen la base imponible.
function netAmounts(lines: Line[], subtotal: number): number[] {
  const scaled = (value: number, digits: number) => BigInt(Math.round(Number(value) * 10 ** digits));
  const divisor = 10n ** 11n;  // un céntimo en la escala del neto
  const rawNets = lines.map((line) => scaled(line.quantity, 4) * scaled(line.unit_price, 4) * (100000n - scaled(line.discount_pct, 3)));
  const exactCents = rawNets.map((value) => Number(value) / 1e11);  // solo para desviaciones de presentación
  let cumulative = 0n, previous = 0n;
  const amounts = rawNets.map((value) => {
    cumulative += value;
    const rounded = (2n * cumulative + divisor) / (2n * divisor);
    const amount = Number(rounded - previous);
    previous = rounded;
    return amount;  // céntimos
  });
  const residual = Math.round(subtotal * 100) - Number(previous);
  if (residual && amounts.length) {
    let target = -1;
    amounts.forEach((amount, index) => {
      const deviation = amount - exactCents[index];
      const fits = residual > 0 ? deviation < 0 : amount > 0 && deviation > 0;
      if (fits && (target < 0 || rawNets[index] > rawNets[target])) target = index;
    });
    if (target < 0) target = amounts.indexOf(Math.max(...amounts));
    amounts[target] += residual;
  }
  return amounts.map((value) => value / 100);
}

function financingText({ financing_terms: terms }: Detail): string {
  return terms ? [terms.level, terms.down_payment != null && `inicial ${money(terms.down_payment)}`,
    terms.installments && `${terms.installments} cuotas`, terms.provider_ref && `orden ${terms.provider_ref}`].filter(Boolean).join(" · ") : "";
}

function printable(doc: Detail, company: string): Printable {
  const nets = netAmounts(doc.lines, doc.subtotal);
  return {
    title: titleOf(doc), number: doc.number, company,
    badge: `${statusLabel[doc.status]} · Sin validez fiscal`,
    date: [`Fecha: ${localDate(doc.doc_date)}`, doc.due_date && `Vence: ${localDate(doc.due_date)}`, `Almacén: ${doc.warehouse.name}`,
      doc.salesperson && `Vendedor: ${doc.salesperson}`].filter(Boolean).join(" · "),
    blocks: [
      { label: "Cliente", lines: [doc.customer.name, doc.customer.tax_id && `RIF/CI: ${doc.customer.tax_id}`, doc.customer.address,
        doc.customer.phone && `Tel.: ${doc.customer.phone}`].filter((line): line is string => !!line) },
      { label: "Condiciones de pago", lines: [`${paymentLabel[doc.payment_method]}${doc.provider ? ` · ${doc.provider.name}` : ""}`, ...(financingText(doc) ? [financingText(doc)] : []),
        `Tasa ${doc.rate_source === "bcv" ? "BCV" : "acordada"}: ${number(doc.exchange_rate, 4)} Bs/USD`, ...(doc.igtf_applies ? ["Pago en divisas (IGTF 3 %)"] : [])] },
      ...(doc.related.length ? [{ label: "Documentos relacionados", lines: doc.related.map((item) => `${item.relation === "source" ? "Viene de" : "Generó"} ${item.number}`) }] : []),
    ],
    columns: [{ label: "SKU", width: 1.2 }, { label: "Descripción", width: 3.4 }, { label: "Cant.", align: "right", width: 0.8 },
      { label: "Precio", align: "right", width: 1.2 }, { label: "Desc.", align: "right", width: 0.8 }, { label: "IVA", align: "right", width: 0.7 },
      { label: "Importe", align: "right", width: 1.3 }],
    rows: doc.lines.map((line, index) => [line.sku ?? "", line.description, number(line.quantity, line.quantity % 1 ? 2 : 0), money(line.unit_price),
      line.discount_pct ? discountText(line.discount_pct) : "—", `${number(line.tax_rate, 0)}%`, money(nets[index])]),
    totals: [{ label: "Subtotal", value: money(doc.gross) }, ...(doc.discount ? [{ label: "Descuento", value: money(-doc.discount) }] : []),
      { label: "Base imponible", value: money(doc.subtotal) }, { label: "IVA", value: money(doc.tax) },
      ...(doc.igtf ? [{ label: "IGTF 3 %", value: money(doc.igtf) }] : []),
      ...(doc.cash_rounding || doc.cash_rounding_bs ? [{ label: "Ajuste por redondeo de efectivo", value: `${money(doc.cash_rounding ?? 0)} (Bs ${number(doc.cash_rounding_bs ?? 0, 2)})` }] : []),
      { label: "Total USD", value: money(doc.total), strong: true }, { label: "Total Bs", value: bs(doc.total_bs), strong: true }],
    notes: doc.notes ?? undefined,
    footer: "Documento sin validez fiscal · Generado con KÓRTEX",
  };
}

function TotalsBox({ totals, rate, margins }: { totals: Totals; rate: number; margins?: boolean }) {
  const rows: [string, string][] = [["Subtotal", money(totals.gross)], ...(totals.discount ? [["Descuento", money(-totals.discount)] as [string, string]] : []),
    ["Base imponible", money(totals.subtotal)], ["IVA", money(totals.tax)], ...(totals.igtf ? [["IGTF 3 %", money(totals.igtf)] as [string, string]] : []),
    ...(totals.cash_rounding || totals.cash_rounding_bs ? [["Ajuste por redondeo", `${money(totals.cash_rounding ?? 0)} (Bs ${number(totals.cash_rounding_bs ?? 0, 2)})`] as [string, string]] : [])];
  return <div className="flex flex-wrap items-end justify-between gap-4">
    {margins && totals.margin != null ? <p className="text-sm text-muted print:hidden">Costo {money(totals.cost)} · Margen {money(totals.margin)}
      {totals.subtotal ? ` (${number(100 * totals.margin / totals.subtotal, 1)}%)` : ""}</p> : <span />}
    <dl className="grid min-w-64 gap-1 text-sm">
      {rows.map(([label, value]) => <div key={label} className="flex justify-between gap-6"><dt className="text-muted">{label}</dt><dd className="tabular-nums">{value}</dd></div>)}
      <div className="flex justify-between gap-6 border-t border-line pt-1 text-base font-semibold"><dt>Total</dt><dd className="tabular-nums">{money(totals.total)}</dd></div>
      <div className="flex justify-between gap-6 font-semibold text-primary"><dt>Total en Bs</dt><dd className="tabular-nums">{bs(totals.total_bs)}</dd></div>
      <div className="text-right text-xs text-muted">Tasa {number(rate, 4)} Bs/USD</div>
    </dl>
  </div>;
}

function Editor({ kind, catalog, initial, onClose, onSaved }: {
  kind: Kind; catalog: Catalog; initial?: Detail; onClose: () => void; onSaved: (id: string) => void;
}) {
  const { tenant } = useSession();
  const [customerId, setCustomerId] = useState(initial?.customer.id ?? "");
  const storeFor = (id: string) => {
    const channel = catalog.customers.find((item) => item.id === id)?.price_list ?? "retail";
    return (catalog.warehouses.find((item) => item.channel === channel) ?? catalog.warehouses[0])?.id ?? "";
  };
  const [warehouseId, setWarehouseId] = useState(initial?.warehouse.id ?? storeFor(""));
  const [docDate, setDocDate] = useState(initial?.doc_date ?? businessDate());
  const [rateSource, setRateSource] = useState<"bcv" | "custom">(initial?.rate_source ?? "bcv");
  const [customRate, setCustomRate] = useState(initial?.rate_source === "custom" ? String(initial.exchange_rate) : "");
  const [bcv, setBcv] = useState<number | null>(null);
  const [payment, setPayment] = useState<Payment>(initial?.payment_method ?? "cash");
  // Las financiadoras se recargan si el servidor rechaza un nivel que otra persona borró o cambió mientras se editaba.
  const [providers, setProviders] = useState(catalog.providers);
  const [providerId, setProviderId] = useState(initial?.provider?.id ?? catalog.providers[0]?.id ?? "");
  const [igtf, setIgtf] = useState(initial?.igtf_applies ?? false);
  const [terms, setTerms] = useState<Terms>(savedTerms(initial?.financing_terms));
  const [lines, setLines] = useState<Line[]>(initial?.lines ?? []);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api<{ bcv: number | null }>(`/facturacion/tasa?day=${docDate}`, { signal: controller.signal }).then((result) => setBcv(result.bcv)).catch(() => setBcv(null));
    return () => controller.abort();
  }, [docDate]);
  const rate = rateSource === "bcv" ? bcv ?? 0 : Number(customRate) || 0;
  const totals = useMemo(() => preview(lines, igtf, rate), [lines, igtf, rate]);
  const provider = payment === "financed" ? providers.find((item) => item.id === providerId) : undefined;
  const financedTotal = useMemo(() => preview(lines, false, rate).total, [lines, rate]);  // la financiada no lleva IGTF
  const matches = query.trim().length < 2 ? [] : catalog.products.filter((product) =>
    `${product.sku} ${product.name}`.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 8);
  const warehouseName = catalog.warehouses.find((item) => item.id === warehouseId)?.name ?? "";
  const customer = catalog.customers.find((item) => item.id === customerId);
  function addProduct(product: Product) {
    setLines([...lines, { product_id: product.id, sku: product.sku, description: product.name, quantity: 1, unit_price: priceFor(product, customer), discount_pct: 0, tax_rate: product.tax_rate }]);
    setQuery("");
  }
  const update = (index: number, patch: Partial<Line>) => setLines(lines.map((line, position) => position === index ? { ...line, ...patch } : line));
  if (!catalog.customers.length || !catalog.warehouses.length || !catalog.products.length) return <Card className="grid gap-2">
    <h2>Faltan datos para facturar</h2>
    <p className="text-sm text-muted">Necesitas al menos un cliente (módulo Clientes) y productos con almacén (módulo Productos y almacén).</p>
    <Button variant="outline" className="justify-self-start" onClick={onClose}>Volver</Button></Card>;
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!lines.length) { setError("Agrega al menos un producto."); return; }
    const problem = provider && resolveTerms(provider, financedTotal, terms).problem;
    if (problem) { setError(problem); return; }
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      const body = JSON.stringify({ kind, customer_id: customerId, warehouse_id: warehouseId, doc_date: docDate,
        due_date: form.get("due_date") || null, salesperson: form.get("salesperson") || null, rate_source: rateSource,
        exchange_rate: rateSource === "custom" ? Number(customRate) : null, payment_method: payment,
        provider_id: payment === "financed" ? providerId : null,
        financing_terms: provider ? termsPayload(provider, financedTotal, terms) : null, igtf_applies: igtf, notes: form.get("notes") || null,
        lines: lines.map(({ product_id, description, quantity, unit_price, discount_pct, tax_rate, source_line_id }) => ({ product_id, description, quantity, unit_price, discount_pct, tax_rate, source_line_id: source_line_id ?? null })) });
      const result = await api<{ id: string }>(initial ? `/facturacion/documentos/${initial.id}` : "/facturacion/documentos", { method: initial ? "PUT" : "POST", body });
      onSaved(result.id);
    } catch (reason) {
      setError((reason as Error).message);
      if (reason instanceof ApiError && reason.status === 422 && provider)
        api<FinancingProvider[]>("/facturacion/financiadoras").then(setProviders).catch(() => undefined);
    } finally { setBusy(false); }
  }
  return <Card className="grid gap-4">
    <h2>{initial ? `Editar ${initial.number}` : newLabel(kind)}</h2>
    <form className="grid gap-4" onSubmit={submit}>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <label className="field-label">Cliente<select className="field" required value={customerId} onChange={(event) => {
          const next = catalog.customers.find((item) => item.id === event.target.value);
          // Los precios siguen la lista del cliente (mayor o detal), salvo los que se editaron a mano.
          setLines(lines.map((line) => {
            const product = catalog.products.find((item) => item.id === line.product_id);
            return product && line.unit_price === priceFor(product, customer) ? { ...line, unit_price: priceFor(product, next) } : line;
          }));
          setCustomerId(event.target.value); setWarehouseId(storeFor(event.target.value)); }}>
          {!customerId && <option value="" disabled>Elige un cliente</option>}
          {catalog.customers.filter((item) => item.is_active !== false || item.id === customerId).map((item) => <option key={item.id} value={item.id}>{item.name}{item.tax_id ? ` · ${item.tax_id}` : ""}{tenant?.has_dual_sales_channels && item.price_list === "wholesale" ? " · mayor" : ""}</option>)}</select>
          {customer && (payment === "credit" || Number(customer.balance) > 0) && <small className={cn("text-xs", customer.available_credit != null && Number(customer.available_credit) < totals.total && "font-semibold text-crimson")}>
            Debe {money(customer.balance ?? 0)}{Number(customer.overdue) > 0 ? ` (vencido ${money(customer.overdue)})` : ""} · {customer.credit_limit == null ? "sin límite" : `disponible ${money(customer.available_credit)}`}{customer.credit_days ? ` · ${customer.credit_days} días` : ""}</small>}</label>
        <label className="field-label">Almacén<select className="field" value={warehouseId} onChange={(event) => setWarehouseId(event.target.value)}>
          {catalog.warehouses.map((item) => <option key={item.id} value={item.id}>{item.name}{item.channel ? ` · ${item.channel === "retail" ? "detal" : "mayor"}` : ""}</option>)}</select></label>
        <label className="field-label">Fecha<input className="field" type="date" required value={docDate} onChange={(event) => setDocDate(event.target.value)} /></label>
        <label className="field-label">Condición de pago<select className="field" value={payment} onChange={(event) => setPayment(event.target.value as Payment)}>
          {(Object.keys(paymentLabel) as Payment[]).filter(key => key !== "financed" || tenant?.permits_financing).map((key) => <option key={key} value={key}>{paymentLabel[key]}</option>)}</select></label>
        {payment === "financed" && <label className="field-label">Financiadora<select className="field" required value={providerId} onChange={(event) => { setProviderId(event.target.value); setTerms(emptyTerms); }}>
          {providers.length ? providers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>) : <option value="">Regístrala en Ventas financiadas</option>}</select></label>}
        {payment === "credit" && <label className="field-label">Vence<input className="field" type="date" name="due_date" min={docDate} defaultValue={initial?.due_date ?? ""} />
          <small className="text-xs text-muted">{customer?.credit_days ? `Vacío: ${customer.credit_days} días desde la fecha` : "Vacío: el mismo día"}</small></label>}
        <label className="flex items-center gap-2 self-end pb-2 text-sm"><input type="checkbox" className="size-5" checked={igtf} onChange={(event) => setIgtf(event.target.checked)} /> Pago en divisas (IGTF 3 %)</label>
        {provider && <div className="sm:col-span-2 xl:col-span-4"><FinancingTermsFields idPrefix="nota" provider={provider} total={financedTotal}
          rate={rate || null} terms={terms} onChange={setTerms} /></div>}
        <details className="sm:col-span-2 xl:col-span-4" open={Boolean(initial?.salesperson) || rateSource === "custom"}>
          <summary className="cursor-pointer text-sm font-semibold text-primary">Más opciones: vendedor y tasa ({rateSource === "bcv" ? `BCV ${bcv ? number(bcv, 4) : "sin publicar"}` : "personalizada"})</summary>
          <div className="mt-3 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <label className="field-label">Vendedor (opcional)<input className="field" name="salesperson" maxLength={120} list="kortex-salespeople" defaultValue={initial?.salesperson ?? ""} />
              <datalist id="kortex-salespeople">{catalog.salespeople.map((name) => <option key={name} value={name} />)}</datalist></label>
            <label className="field-label">Tasa de cambio<select className="field" value={rateSource} onChange={(event) => setRateSource(event.target.value as "bcv" | "custom")}>
              <option value="bcv">BCV del día {bcv ? `(${number(bcv, 4)})` : "(sin publicar)"}</option><option value="custom">Personalizada</option></select></label>
            {rateSource === "custom" && <label className="field-label">Bs por USD<input className="field" type="number" min="0.000001" step="any" required value={customRate} onChange={(event) => setCustomRate(event.target.value)} /></label>}
          </div>
        </details>
      </div>
      <fieldset className="grid gap-3 rounded-xl border border-line p-3">
        <legend className="px-2 font-semibold">Productos</legend>
        <div className="relative">
          <label className="field-label">Buscar producto por SKU o nombre<input className="field" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Escribe el SKU o el nombre"
            onKeyDown={(event) => {
              if (event.key !== "Enter") return;
              event.preventDefault();  // Enter o el lector agregan el producto; no guardan el borrador
              const pick = catalog.products.find((item) => item.sku.toLowerCase() === query.trim().toLowerCase()) ?? matches[0];
              if (pick) addProduct(pick);
            }} /></label>
          {matches.length > 0 && <ul className="absolute z-10 mt-1 grid w-full gap-0.5 rounded-xl border border-line bg-white p-1 shadow-lg">
            {matches.map((product) => <li key={product.id}><button type="button" className="flex w-full justify-between gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-canvas"
              onClick={() => addProduct(product)}>
              <span><span className="font-mono text-xs">{product.sku}</span> · {product.name}</span>
              <span className="text-muted">{money(priceFor(product, catalog.customers.find((item) => item.id === customerId)))} · {number(product.stock[warehouseName] ?? 0)} en {warehouseName}</span></button></li>)}
          </ul>}
        </div>
        {lines.length ? <div className="overflow-x-auto"><table className="data-table max-sm:block">
          <thead className="max-sm:hidden"><tr><th>Producto</th><th className="text-right">Cantidad</th><th className="text-right">Precio USD</th><th className="text-right">Desc. %</th><th className="text-right">IVA %</th><th className="text-right">Importe</th><th><span className="sr-only">Quitar</span></th></tr></thead>
          <tbody>{lines.map((line, index) => {
            const stock = catalog.products.find((item) => item.id === line.product_id)?.stock[warehouseName] ?? 0;
            return <tr key={index} className="max-sm:mb-3 max-sm:grid max-sm:grid-cols-2 max-sm:gap-2 max-sm:rounded-xl max-sm:border max-sm:border-line max-sm:p-2 max-sm:[&>td]:border-0 max-sm:[&>td]:p-0">
              <td className="max-sm:col-span-2"><input className="field min-w-48 max-sm:min-w-0 max-sm:w-full" aria-label="Descripción" value={line.description} maxLength={200} onChange={(event) => update(index, { description: event.target.value })} />
                <small className={cn("text-muted", kind !== "quote" && stock < line.quantity && "font-semibold text-crimson")}>{line.sku} · {number(stock)} en {warehouseName}</small></td>
              <td data-label="Cantidad" className="max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><input className="field w-24 text-right max-sm:w-full" aria-label="Cantidad" type="number" min="0.0001" step="any" required value={line.quantity} onChange={(event) => update(index, { quantity: Number(event.target.value) })} /></td>
              <td data-label="Precio USD" className="max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><input className="field w-28 text-right max-sm:w-full" aria-label="Precio" type="number" min="0" step="0.01" required value={line.unit_price} onChange={(event) => update(index, { unit_price: Number(event.target.value) })} /></td>
              <td data-label="Desc. %" className="max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><input className="field w-20 text-right max-sm:w-full" aria-label="Descuento" type="number" min="0" max="100" step="0.01" value={line.discount_pct} onChange={(event) => update(index, { discount_pct: Number(event.target.value) })} /></td>
              <td data-label="IVA %" className="max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><select className="field w-20 max-sm:w-full" aria-label="IVA" value={line.tax_rate} onChange={(event) => update(index, { tax_rate: Number(event.target.value) })}>
                {[16, 8, 0].map((value) => <option key={value} value={value}>{value}</option>)}</select></td>
              <td className="text-right max-sm:self-center max-sm:text-left max-sm:font-semibold">{money(line.quantity * line.unit_price * (1 - line.discount_pct / 100))}</td>
              <td className="max-sm:text-right"><Button variant="ghost" aria-label={`Quitar ${line.description}`} onClick={() => setLines(lines.filter((_, position) => position !== index))}>Quitar</Button></td>
            </tr>;
          })}</tbody></table></div> : <p className="empty">Busca un producto para agregarlo.</p>}
      </fieldset>
      <label className="field-label">Notas (opcional)<textarea className="field" name="notes" rows={2} maxLength={1000} defaultValue={initial?.notes ?? ""} /></label>
      <TotalsBox totals={totals} rate={rate} />
      {error && <p role="alert" className="notice-error">{error}</p>}
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={onClose}>Cancelar</Button>
        <Button type="submit" disabled={busy || !rate}>{busy ? "Guardando…" : "Guardar borrador"}</Button></div>
    </form>
  </Card>;
}
