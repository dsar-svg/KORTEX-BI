import type { Printable } from "@/lib/printable";
import { localDate, money, number } from "@/lib/utils";

export type PaymentPart = {
  currency: "USD" | "VES"; amount: number; amount_usd: number; method: string | null; bank: string | null; reference: string | null; reconstructed: boolean;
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
  products: { sku: string | null; product_name: string; quantity: number; unit_price: number; unit_cost: number; is_opening_balance?: boolean }[];
};

const bs = (value: number | null | undefined) => value == null ? "No disponible" : `Bs ${number(value, 2)}`;
const usd = (value: number) => money(value);
const rateLabel = { bcv: "Tasa BCV", custom: "Tasa personalizada", imported: "Tasa importada", unknown: "Tasa de la venta" } as const;

export const CHUNK_ROWS = 496; // 500 filas máximo en el endpoint, reservando 2 filas de sección y margen de seguridad

export function statementChunks(sale: FinancedDetail): { label: string; rows: string[][] }[] {
  const products: string[][] = sale.products.map((p) => [
    p.is_opening_balance ? "Apertura" : (p.sku ?? "Producto"),
    p.product_name,
    number(p.quantity, 4),
    usd(p.unit_price),
    usd(p.quantity * p.unit_price),
    p.is_opening_balance ? "Saldo de apertura" : `Costo ${usd(p.unit_cost)}`,
  ]);
  const installments: string[][] = sale.installments.flatMap((item) => {
    const parts = item.payments.map((part) => `${part.currency === "USD" ? usd(part.amount) : bs(part.amount)}${part.reconstructed ? " (reconstr.)" : ""}`).join(" + ");
    const methods = [...new Set(item.payments.map((part) => [part.method, part.bank, part.reference && `Ref. ${part.reference}`].filter(Boolean).join(" · ")).filter(Boolean))].join(" | ");
    const deposit = item.historical_deposit ? `Depósito ${item.historical_deposit}`
      : item.deposit_number != null ? `LIQ-${String(item.deposit_number).padStart(5, "0")}` : "";
    const withheld = item.withheld_bs != null ? (item.withheld_bs < 0 ? ` · Sobrante ${bs(-item.withheld_bs)}` : ` · Retención ${bs(item.withheld_bs)}`) : "";
    const igtf = item.number === 0 && sale.igtf_usd > 0 ? ` · Incluye IGTF ${usd(sale.igtf_usd)}` : "";
    const state = item.paid_date ? `Cobrada ${localDate(item.paid_date)}` : item.overdue ? "Vencida" : "Pendiente";
    const row = [
      item.number === 0 ? "Inicial" : `Cuota ${item.number}`,
      methods || (item.paid_date ? "Cobro registrado" : "Sin cobro"),
      localDate(item.due_date),
      usd(item.amount_usd),
      parts || "—",
      `${state}${item.bcv_rate ? ` · BCV ${number(item.bcv_rate, 4)}` : ""}${deposit ? ` · ${deposit}` : ""}${withheld}${igtf}`,
    ];
    return item.number === 0 && sale.igtf_usd > 0
      ? [row, ["IGTF (3%)", "Impuesto incluido en el cobro de la inicial (no es principal)", "", usd(sale.igtf_usd), "", ""]]
      : [row];
  });
  const result: { label: string; rows: string[][] }[] = [];
  for (let i = 0; i < products.length; i += CHUNK_ROWS) result.push({ label: "Productos vendidos", rows: products.slice(i, i + CHUNK_ROWS) });
  for (let i = 0; i < installments.length; i += CHUNK_ROWS) result.push({ label: "Calendario de cuotas", rows: installments.slice(i, i + CHUNK_ROWS) });
  return result;
}

export function buildFinancedStatement(sale: FinancedDetail, company: string, chunkIndex = 0): Printable {
  const chunks = statementChunks(sale);
  const chunk = chunks[chunkIndex] ?? chunks[0];
  const totalChunks = chunks.length;
  const pendingBs = sale.bcv_today == null ? null : sale.pending_usd * sale.bcv_today;
  const missingRates = !sale.binance_complete;
  const reconciliation = Math.abs(sale.shortfall_usd) > 0.004
    ? [`Diferencia entre cuotas canceladas y valor cobrado a BCV: ${sale.shortfall_usd > 0 ? "Faltó" : "Exceso de"} ${usd(Math.abs(sale.shortfall_usd))}`]
    : [];
  const shortCode = sale.reference ? sale.reference.replace(/[^A-Za-z0-9_.-]+/g, "-").slice(0, 24) : sale.id.slice(0, 8);

  return {
    title: "Estado de cuenta de venta financiada",
    number: `VF-${shortCode}`.slice(0, 40),
    filename: totalChunks > 1 ? `estado-financiado-parte-${chunkIndex + 1}-de-${totalChunks}` : undefined,
    company,
    badge: `${sale.status === "paid" ? "Saldada" : sale.status === "overdue" ? "Atrasada" : "Al día"}${totalChunks > 1 ? ` · Parte ${chunkIndex + 1} de ${totalChunks}` : ""}`,
    date: `Corte: ${localDate(sale.as_of)}`,
    blocks: [
      { label: "Cliente y financiadora", lines: [
        sale.customer_name, sale.provider, sale.level ? `Nivel: ${sale.level}` : "", sale.provider_ref ? `Orden: ${sale.provider_ref}` : "",
      ].filter(Boolean) },
      { label: "Venta y tasa", lines: [
        `Fecha: ${localDate(sale.sale_date)}`,
        `${rateLabel[sale.rate_source]}: ${number(sale.base_rate, 4)} Bs/USD`,
        `Comisión: ${number(sale.commission_pct, 2)}% (${usd(sale.commission)})`,
        sale.history_batch ? `Importada · Lote ${sale.history_batch}` : "",
      ].filter(Boolean) },
    ],
    columns: [
      { label: "Concepto / Cuota", width: 1.3 }, { label: "Detalle", width: 2.6 }, { label: "Fecha / Cant.", align: "right", width: 1.1 },
      { label: "Monto USD", align: "right", width: 1.1 }, { label: "Cobro / Importe", align: "right", width: 1.3 }, { label: "Estado / Notas", width: 2.2 },
    ],
    rows: [[`${chunk.label.toUpperCase()}`, "", "", "", "", ""], ...chunk.rows],
    totals: chunkIndex === 0 ? [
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
    ] : [],
    notes: [
      ...reconciliation,
      missingRates ? "Advertencia: hay cobros sin tasa Binance disponible; la pérdida mostrada solo cubre las cuotas con tasa publicada." : "",
      "Las cuotas son fijas en USD y se pagan en Bs a la tasa BCV del día de pago. La pérdida real surge al cambiar esos Bs al dólar Binance.",
      "El efectivo en Bs excluye equivalentes de cobros en divisas y cuenta una sola vez el bruto asignado a cada depósito.",
    ].filter(Boolean).join(" "),
    footer: "Documento informativo sin validez fiscal · Generado con KÓRTEX",
  };
}
