"use client";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DocumentActions } from "@/components/ui/document-actions";
import { excelDocument } from "@/lib/printable";
import { localDate, money, number } from "@/lib/utils";
import { buildFinancedStatement, statementChunks, type FinancedDetail } from "./statement";

const bs = (value: number | null | undefined) => value == null ? "No disponible" : `Bs ${number(value, 2)}`;
const usd = (value: number) => money(value);
const rateLabel = { bcv: "Tasa BCV", custom: "Tasa personalizada", imported: "Tasa importada", unknown: "Tasa de la venta" } as const;

export function FinancedStatementCard({ sale, company, onClose }: { sale: FinancedDetail; company: string; onClose: () => void }) {
  const chunks = statementChunks(sale);
  const pendingBs = sale.bcv_today == null ? null : sale.pending_usd * sale.bcv_today;
  return <Card className="grid gap-4 border-primary/30">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">Estado de cuenta · Corte {localDate(sale.as_of)}</p>
        <h3>{sale.customer_name} · {sale.provider}</h3>
        <p className="text-sm text-muted">
          {sale.level ? `${sale.level} · ` : ""}{sale.provider_ref ? `Orden ${sale.provider_ref} · ` : ""}
          Venta {localDate(sale.sale_date)} · {rateLabel[sale.rate_source]} {number(sale.base_rate, 4)} · Comisión {number(sale.commission_pct, 2)}%
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <DocumentActions
          doc={() => buildFinancedStatement(sale, company)}
          filename={`estado-financiado-${sale.reference || sale.id.slice(0, 8)}`}
          excelPath="/financiamiento/exportar"
          onExcel={async () => {
            for (let index = 0; index < chunks.length; index += 1) {
              await excelDocument(buildFinancedStatement(sale, company, index), "/financiamiento/exportar");
            }
          }}
        />
        <Button variant="outline" onClick={onClose}>Ocultar</Button>
      </div>
    </div>
    <dl className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Total de la venta</dt><dd className="font-semibold">{usd(sale.price)}</dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Principal cobrado a BCV</dt><dd className="font-semibold">{usd(sale.collected_usd_bcv)}</dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Saldo pendiente</dt><dd className="font-semibold">{usd(sale.pending_usd)}<small className="block text-muted">{bs(pendingBs)}</small></dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Efectivo recibido en Bs (neto)</dt><dd className="font-semibold">{bs(sale.net_bs_received)}<small className="block text-muted">Bruto {bs(sale.gross_bs_total)}</small></dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Comisión esperada</dt><dd className="font-semibold">{usd(sale.commission)}<small className="block text-muted">Retenida est. {usd(sale.commission_withheld)}{sale.surplus_bs > 0 ? ` · Sobrante ${bs(sale.surplus_bs)}` : ""}</small></dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Margen esperado</dt><dd className="font-semibold">{usd(sale.expected_margin)}</dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Pérdida acumulada vs. Binance</dt><dd className="font-semibold text-crimson">{usd(sale.exchange_loss_binance)}</dd></div>
      {Math.abs(sale.shortfall_usd) > 0.004 && <div className="rounded-xl bg-amber-soft p-3"><dt className="text-xs text-muted">Diferencia de conciliación</dt><dd className="font-semibold">{sale.shortfall_usd > 0 ? "Faltó" : "Exceso de"} {usd(Math.abs(sale.shortfall_usd))}</dd></div>}
    </dl>
    {!sale.binance_complete && <p className="notice-error">Hay cobros sin tasa Binance disponible: la pérdida mostrada solo cubre las cuotas con tasa publicada.</p>}
    <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Producto</th><th>SKU</th><th className="text-right">Cant.</th><th className="text-right">Precio</th><th className="text-right">Importe</th></tr></thead>
      <tbody>{sale.products.map((p, index) => <tr key={index}><td>{p.product_name}</td><td className="font-mono text-xs">{p.sku ?? "—"}</td>
        <td className="text-right">{number(p.quantity, 4)}</td><td className="text-right">{usd(p.unit_price)}</td><td className="text-right">{usd(p.quantity * p.unit_price)}</td></tr>)}</tbody>
    </table></div>
    <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Cuota</th><th>Vence</th><th className="text-right">USD</th><th>Cobro</th><th>Partes del pago</th><th>Depósito / retención</th></tr></thead>
      <tbody>{sale.installments.map((item) => <tr key={item.number} className={item.overdue ? "bg-red-50/50" : undefined}>
        <td className="font-medium">{item.number === 0 ? "Inicial" : `Cuota ${item.number}`}</td>
        <td className="whitespace-nowrap">{localDate(item.due_date)}</td>
        <td className="text-right">{usd(item.amount_usd)}</td>
        <td>{item.paid_date ? <>{localDate(item.paid_date)}<small className="block text-muted">{[...new Set(item.payments.map((p) => [p.method, p.bank, p.reference && `Ref. ${p.reference}`].filter(Boolean).join(" · ")))].join(" | ")}</small></> : item.overdue ? <span className="font-semibold text-crimson">Vencida</span> : "Pendiente"}</td>
        <td>{item.payments.map((p, i) => <small key={i} className="block">{p.currency === "USD" ? usd(p.amount) : bs(p.amount)}{p.reconstructed ? " (reconstr.)" : ""}</small>)}</td>
        <td>{item.historical_deposit ? `Depósito ${item.historical_deposit}` : item.deposit_number != null ? `LIQ-${String(item.deposit_number).padStart(5, "0")}` : "—"}
          {item.withheld_bs != null && <small className="block text-muted">{item.withheld_bs < 0 ? `Sobrante ${bs(-item.withheld_bs)}` : `Retención ${bs(item.withheld_bs)}`}</small>}</td>
      </tr>)}</tbody>
    </table></div>
    <p className="text-xs text-muted">Las cuotas son fijas en USD y se pagan en Bs a la tasa BCV del día de pago. La pérdida real surge al cambiar esos Bs al dólar Binance. El efectivo en Bs excluye equivalentes de divisas y cuenta una sola vez el bruto asignado a cada depósito.</p>
  </Card>;
}
