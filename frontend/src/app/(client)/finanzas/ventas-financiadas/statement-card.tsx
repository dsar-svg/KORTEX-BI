"use client";

import { useMemo } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DocumentActions } from "@/components/ui/document-actions";
import { excelDocument } from "@/lib/printable";
import { localDate, money, number } from "@/lib/utils";
import { calendarStatementRows, prepareFinancedStatement, statusText, type FinancedDetail } from "./statement";

const bs = (value: number | null | undefined) => value == null ? "No disponible" : `Bs ${number(value, 2)}`;
const usd = (value: number | null | undefined) => value == null ? "Desconocido" : money(value);
const rateLabel = { bcv: "Tasa BCV", custom: "Tasa personalizada", imported: "Tasa importada", unknown: "Tasa de la venta" } as const;

export function FinancedStatementCard({ sale, company, disabled, onClose }: { sale: FinancedDetail; company: string; disabled?: boolean; onClose: () => void }) {
  const prepared = useMemo(() => prepareFinancedStatement(sale, company), [sale, company]);
  const calendarRows = useMemo(() => calendarStatementRows(sale), [sale]);
  const pendingBs = sale.bcv_today == null ? null : sale.pending_usd * sale.bcv_today;
  return <Card className="grid gap-4 border-primary/30">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 break-words">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">{company || "Empresa"} · Corte {localDate(sale.as_of)}</p>
        <h3 className="flex flex-wrap items-center gap-2">{sale.customer_name} · {sale.provider}
          <span className="rounded-full bg-canvas px-2 py-0.5 text-xs font-semibold">{statusText[sale.status]}</span></h3>
        <p className="text-sm text-muted">
          {sale.level ? `${sale.level} · ` : ""}Venta {localDate(sale.sale_date)} · {rateLabel[sale.rate_source]} {number(sale.base_rate, 4)} · Comisión {number(sale.commission_pct, 2)}%
        </p>
        <p className="text-sm text-muted break-all">Orden: {sale.provider_ref || "Sin número de orden"}</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <DocumentActions
          disabled={disabled}
          doc={() => prepared.full}
          filename={`estado-financiado-${sale.reference || sale.id.slice(0, 8)}`}
          excelPath="/financiamiento/exportar"
          onExcel={async () => {
            for (const part of prepared.excelParts) {
              await excelDocument(part, "/financiamiento/exportar");
            }
          }}
        />
        <Button variant="outline" onClick={onClose}>Ocultar</Button>
      </div>
    </div>
    <dl className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Total de la venta</dt><dd className="font-semibold">{usd(sale.price)}</dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Principal cobrado a BCV</dt><dd className="font-semibold">{usd(sale.collected_usd_bcv)}</dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Saldo pendiente</dt><dd className="font-semibold">{usd(sale.pending_usd)}<small className="block text-muted">{sale.bcv_today ? `${bs(pendingBs)} a BCV ${number(sale.bcv_today, 2)}` : "Equivalente en Bs no disponible"}</small></dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Efectivo recibido en Bs (neto)</dt><dd className="font-semibold">{bs(sale.net_bs_received)}<small className="block text-muted">Bruto {bs(sale.gross_bs_total)}</small></dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Comisión esperada</dt><dd className="font-semibold">{usd(sale.commission)}<small className="block text-muted">Retenida est. {usd(sale.commission_withheld)}{sale.surplus_bs > 0 ? ` · Sobrante ${bs(sale.surplus_bs)}` : ""}</small></dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Margen esperado</dt><dd className="font-semibold">{usd(sale.expected_margin)}</dd></div>
      <div className="rounded-xl bg-canvas p-3"><dt className="text-xs text-muted">Pérdida acumulada vs. Binance</dt><dd className="font-semibold text-crimson">{usd(sale.exchange_loss_binance)}</dd></div>
      {Math.abs(sale.shortfall_usd) > 0.004 && <div className="rounded-xl bg-amber-soft p-3"><dt className="text-xs text-muted">Diferencia de conciliación</dt><dd className="font-semibold">{sale.shortfall_usd > 0 ? "Faltó" : "Exceso de"} {usd(Math.abs(sale.shortfall_usd))}</dd></div>}
    </dl>
    {!sale.binance_complete && <p className="notice-error">Hay cobros sin tasa Binance disponible: la pérdida mostrada solo cubre las cuotas con tasa publicada.</p>}
    <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Producto</th><th>SKU</th><th className="text-right">Cant.</th><th className="text-right">Precio</th><th className="text-right">Importe</th></tr></thead>
      <tbody>{sale.products.map((p, index) => <tr key={index}><td className="break-words">{p.product_name}</td><td className="font-mono text-xs break-all">{p.sku ?? "—"}</td>
        <td className="text-right">{number(p.quantity, 4)}</td><td className="text-right">{usd(p.unit_price)}</td><td className="text-right">{usd(p.quantity * p.unit_price)}</td></tr>)}</tbody>
    </table></div>
    <div className="overflow-x-auto"><table className="data-table">
      <thead><tr><th>Cuota</th><th>Detalle / Método</th><th>Vence</th><th className="text-right">Monto USD</th><th className="text-right">Cobro / Importe</th><th>Estado / Notas</th></tr></thead>
      <tbody>{calendarRows.map((row) => <tr key={row.key} className={row.notes.startsWith("Vencida") ? "bg-red-50/50" : undefined}>
        <td className="font-medium whitespace-nowrap">{row.concept}</td>
        <td className="break-words">{row.detail}</td>
        <td className="whitespace-nowrap">{row.date}</td>
        <td className="text-right whitespace-nowrap">{row.amountUsd}</td>
        <td className="text-right whitespace-nowrap">{row.payment}</td>
        <td className="text-sm">{row.notes}</td>
      </tr>)}</tbody>
    </table></div>
    <p className="text-xs text-muted">Las cuotas son fijas en USD y se pagan en Bs a la tasa BCV del día de pago. La pérdida real surge al cambiar esos Bs al dólar Binance. El efectivo en Bs excluye equivalentes de divisas y cuenta una sola vez el bruto asignado a cada depósito.</p>
  </Card>;
}
