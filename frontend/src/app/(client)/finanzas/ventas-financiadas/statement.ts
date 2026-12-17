import type { Printable } from "@/lib/printable";
import { localDate, money, number } from "@/lib/utils";

export type PaymentPart = {
  currency: "USD" | "VES"; amount: number; amount_usd: number | null; method: string | null; bank: string | null; reference: string | null; reconstructed: boolean;
};
export type StatementInstallment = {
  number: number; due_date: string; amount_usd: number; paid_date: string | null; overdue: boolean;
  bcv_rate?: number; usd_bcv?: number; deposit_number?: number | null; historical_deposit?: string | null;
  withheld_bs?: number | null; payments: PaymentPart[];
};
export type FinancedDetail = {
  id: string; reference: string | null; customer_name: string; sale_date: string; provider: string; base_rate: number;
  rate_source: "bcv" | "custom" | "imported" | "unknown"; level: string | null; provider_ref: string | null;
  price: number; cost: number; commission: number; commission_pct: number; expected_margin: number; total_bs: number; pending_usd: number;
  paid_installments: number; installments: StatementInstallment[]; complete: boolean; exchange_loss_binance: number;
  overdue_installments: number; status: "paid" | "overdue" | "current";
  collected_usd_bcv: number; shortfall_usd: number; binance_complete: boolean;
  igtf_usd: number; gross_bs_total: number; net_bs_received: number; bcv_today: number | null; as_of: string;
  history_batch?: string | null; commission_withheld: number; surplus_bs: number;
  products: { sku: string | null; product_name: string; quantity: number; unit_price: number; unit_cost: number; amount_usd?: number; is_opening_balance?: boolean }[];
};

export type StatementRow = {
  key: string; section?: boolean;
  concept: string; detail: string; date: string; amountUsd: string; payment: string; notes: string;
};

const bs = (value: number | null | undefined) => value == null ? "No disponible" : `Bs ${number(value, 2)}`;
const usd = (value: number | null | undefined) => value == null ? "Desconocido" : money(value);
export const statusText = { paid: "Saldada", overdue: "Atrasada", current: "Al día" } as const;
const rateLabel = { bcv: "Tasa BCV", custom: "Tasa personalizada", imported: "Tasa importada", unknown: "Tasa de la venta" } as const;

export const CHUNK_ROWS = 496; // 500 filas máximo en el endpoint, reservando margen de seguridad

const partAmount = (part: PaymentPart) => `${part.currency === "USD" ? usd(part.amount) : bs(part.amount)}${part.reconstructed ? " (reconstr.)" : ""}`;
const partMethod = (part: PaymentPart) => [part.method, part.bank, part.reference && `Ref. ${part.reference}`].filter(Boolean).join(" · ") || "Cobro registrado";

export function productStatementRows(sale: FinancedDetail): StatementRow[] {
  return sale.products.map((p, index) => ({
    key: `p-${index}`,
    concept: p.is_opening_balance ? "Apertura" : (p.sku ?? "Producto"),
    detail: p.product_name,
    date: number(p.quantity, 4),
    amountUsd: usd(p.unit_price),
    payment: usd(p.amount_usd ?? p.quantity * p.unit_price),
    notes: p.is_opening_balance ? "Saldo de apertura" : `Costo ${usd(p.unit_cost)}`,
  }));
}

export function calendarStatementRows(sale: FinancedDetail): StatementRow[] {
  return sale.installments.flatMap((item) => {
    const parts = item.payments;
    const state = item.paid_date ? `Cobrada ${localDate(item.paid_date)}` : item.overdue ? "Vencida" : "Pendiente";
    const deposit = item.historical_deposit ? `Depósito ${item.historical_deposit}`
      : item.deposit_number != null ? `LIQ-${String(item.deposit_number).padStart(5, "0")}` : "";
    const withheld = item.withheld_bs != null ? (item.withheld_bs < 0 ? ` · Sobrante ${bs(-item.withheld_bs)}` : ` · Retención ${bs(item.withheld_bs)}`) : "";
    const notes = `${state}${item.bcv_rate ? ` · BCV ${number(item.bcv_rate, 4)}` : ""}${deposit ? ` · ${deposit}` : ""}${withheld}`;
    const main: StatementRow = {
      key: `q-${item.number}`,
      concept: item.number === 0 ? "Inicial" : `Cuota ${item.number}`,
      detail: parts[0] ? partMethod(parts[0]) : "Sin cobro",
      date: localDate(item.due_date),
      amountUsd: usd(item.amount_usd),
      payment: parts[0] ? partAmount(parts[0]) : "—",
      notes,
    };
    const extra = parts.slice(1).map((part, index) => ({
      key: `q-${item.number}-part-${index + 1}`,
      concept: `↳ Parte ${index + 2}`,
      detail: partMethod(part),
      date: "",
      amountUsd: "",
      payment: partAmount(part),
      notes: "",
    }));
    const igtf: StatementRow[] = item.number === 0 && sale.igtf_usd > 0 ? [{
      key: "igtf",
      concept: "IGTF (3%)",
      detail: "Incluido en el cobro de la inicial (no es principal)",
      date: "",
      amountUsd: usd(sale.igtf_usd),
      payment: "",
      notes: "",
    }] : [];
    return [main, ...extra, ...igtf];
  });
}

export function allStatementRows(sale: FinancedDetail): StatementRow[] {
  return [
    { key: "sec-products", section: true, concept: "PRODUCTOS VENDIDOS", detail: "", date: "", amountUsd: "", payment: "", notes: "" },
    ...productStatementRows(sale),
    { key: "sec-calendar", section: true, concept: "CALENDARIO DE CUOTAS", detail: "", date: "", amountUsd: "", payment: "", notes: "" },
    ...calendarStatementRows(sale),
  ];
}

export function statementChunks(sale: FinancedDetail): { label: string; rows: StatementRow[] }[] {
  const rows = allStatementRows(sale);
  const result: { label: string; rows: StatementRow[] }[] = [];
  for (let i = 0; i < rows.length; i += CHUNK_ROWS) {
    const slice = rows.slice(i, i + CHUNK_ROWS);
    const sections = slice.filter(row => row.section).map(row => row.concept.toLowerCase());
    result.push({ label: sections.join(" y ") || "continuación", rows: slice });
  }
  return result;
}

export type PreparedStatement = {
  full: Printable;
  excelParts: Printable[];
};

export function prepareFinancedStatement(sale: FinancedDetail, company: string): PreparedStatement {
  const rows = allStatementRows(sale);
  const formatted = rows.map(row => [row.concept, row.detail, row.date, row.amountUsd, row.payment, row.notes]);
  const totalChunks = Math.max(1, Math.ceil(formatted.length / CHUNK_ROWS));
  const pendingBs = sale.bcv_today == null ? null : sale.pending_usd * sale.bcv_today;
  const reconciliation = Math.abs(sale.shortfall_usd) > 0.004
    ? [`Diferencia entre cuotas canceladas y valor cobrado a BCV: ${sale.shortfall_usd > 0 ? "Faltó" : "Exceso de"} ${usd(Math.abs(sale.shortfall_usd))}.`]
    : [];
  const shortCode = sale.reference ? sale.reference.replace(/[^A-Za-z0-9_.-]+/g, "-").slice(0, 24) : sale.id.slice(0, 8);
  const totals: Printable["totals"] = [
    { label: "Total de la venta (USD)", value: usd(sale.price) },
    { label: "Principal cobrado a BCV (USD)", value: usd(sale.collected_usd_bcv) },
    { label: "Saldo pendiente (USD)", value: usd(sale.pending_usd) },
    { label: `Saldo pendiente (${sale.bcv_today ? `BCV ${number(sale.bcv_today, 2)}` : "sin tasa"})`, value: bs(pendingBs) },
    { label: "Efectivo recibido en Bs (neto)", value: bs(sale.net_bs_received) },
    { label: "Bruto en Bs", value: bs(sale.gross_bs_total) },
    { label: "Comisión esperada", value: usd(sale.commission) },
    { label: "Comisión retenida estimada", value: usd(sale.commission_withheld) },
    ...(sale.surplus_bs > 0 ? [{ label: "Sobrante en Bs", value: bs(sale.surplus_bs) }] : []),
    { label: "Margen esperado", value: usd(sale.expected_margin) },
    { label: "Pérdida acumulada vs. Binance", value: usd(sale.exchange_loss_binance), strong: true },
  ];
  const base: Printable = {
    title: "Estado de cuenta de venta financiada",
    number: `VF-${shortCode}`.slice(0, 40),
    company,
    badge: statusText[sale.status],
    date: `Corte: ${localDate(sale.as_of)}`,
    blocks: [
      { label: "Cliente y financiadora", lines: [
        sale.customer_name, sale.provider, sale.level ? `Nivel: ${sale.level}` : "",
      ].filter(Boolean) },
      { label: "Orden de la financiadora", lines: [sale.provider_ref || "Sin número de orden"] },
      { label: "Venta y tasa", lines: [
        `Fecha: ${localDate(sale.sale_date)}`,
        `${rateLabel[sale.rate_source]}: ${number(sale.base_rate, 4)} Bs/USD`,
        `Comisión: ${number(sale.commission_pct, 2)}% (${usd(sale.commission)})`,
        sale.history_batch ? `Importada · Lote ${sale.history_batch}` : "",
      ].filter(Boolean) },
    ],
    columns: [
      { label: "Concepto / Cuota", width: 1.3 }, { label: "Detalle / Método", width: 2.6 }, { label: "Vence / Cant.", align: "right", width: 1.1 },
      { label: "Monto USD", align: "right", width: 1.1 }, { label: "Cobro / Importe", align: "right", width: 1.3 }, { label: "Estado / Notas", width: 2.2 },
    ],
    rows: formatted,
    totals,
    notes: [
      ...reconciliation,
      !sale.binance_complete ? "Advertencia: hay cobros sin tasa Binance; la pérdida solo cubre cuotas con tasa publicada." : "",
      "Cuotas fijas en USD pagadas en Bs a la BCV del día; la pérdida surge al cambiar esos Bs al dólar Binance.",
      "El efectivo en Bs excluye cobros en divisas y cuenta una vez el bruto de cada depósito.",
    ].filter(Boolean).join(" "),
    footer: "Documento informativo sin validez fiscal · Generado con KÓRTEX",
  };
  const excelParts = totalChunks === 1 ? [base] : Array.from({ length: totalChunks }, (_, index) => ({
    ...base,
    filename: `estado-financiado-parte-${index + 1}-de-${totalChunks}`,
    badge: `${statusText[sale.status]} · Parte ${index + 1} de ${totalChunks}`,
    rows: formatted.slice(index * CHUNK_ROWS, (index + 1) * CHUNK_ROWS),
    totals: index === 0 ? totals : [],
  }));
  return { full: base, excelParts };
}

export function buildFinancedStatement(sale: FinancedDetail, company: string, chunkIndex?: number): Printable {
  const prepared = prepareFinancedStatement(sale, company);
  return chunkIndex === undefined ? prepared.full : (prepared.excelParts[chunkIndex] ?? prepared.excelParts[0]);
}
