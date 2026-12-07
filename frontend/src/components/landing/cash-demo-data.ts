import { businessDate } from "@/lib/utils";

export type CollectionMode = "weekly" | "installments";
export type Delay = "history" | "0" | "7" | "14";

type PastDeposit = { due: number; received: number };
// Fechas relativas al inicio de la proyección. Solo incluye depósitos ficticios conciliados.
const installmentHistory: PastDeposit[] = [
  { due: -54, received: -54 }, { due: -52, received: -50 }, { due: -49, received: -48 },
  { due: -46, received: -42 }, { due: -40, received: -41 }, { due: -37, received: -34 },
  { due: -31, received: -29 }, { due: -28, received: -28 }, { due: -23, received: -17 },
  { due: -18, received: -18 }, { due: -14, received: -9 }, { due: -8, received: -6 },
];

export function summarizeTiming(history: PastDeposit[]) {
  const offsets = history.filter(({ due, received }) => due < 0 && received < 0)
    .map(({ due, received }) => Math.max(0, received - due)).sort((a, b) => a - b);
  const count = offsets.length;
  const middle = Math.floor(count / 2);
  const medianDays = count < 5 ? null : Math.round((offsets[middle] + offsets[Math.floor((count - 1) / 2)]) / 2);
  return { count, onTime: offsets.filter(days => days === 0).length, medianDays };
}

export const openingCash = 160_000;
export const sources = {
  cashea: { name: "Cashea", fee: 0.04, history: installmentHistory },
  norte: { name: "Cuota Norte", fee: 0.025, history: [] },
  propio: { name: "Crédito propio", fee: 0, history: [] },
};
export type Source = keyof typeof sources;

// Importes en centavos. El día 0 es el inicio del período ilustrativo.
type Sale = {
  id: string; customer: string; source: Source; sold: number; down: number; financed: number;
  count: number; interval: number; received: (number | null)[]; advance?: boolean;
};
const agreements: Sale[] = [
  { id: "F-1048", customer: "Comercial Acacia", source: "cashea", sold: -12, down: 100_000, financed: 400_000, count: 3, interval: 14, received: [] },
  { id: "F-1053", customer: "Inversiones Naranjo", source: "norte", sold: -5, down: 100_000, financed: 300_000, count: 3, interval: 15, received: [] },
  { id: "F-1031", customer: "Mercado La Plaza", source: "propio", sold: -20, down: 0, financed: 240_000, count: 3, interval: 14, received: [-4] },
  { id: "F-1059", customer: "Tienda Arce", source: "cashea", sold: 0, down: 0, financed: 180_000, count: 3, interval: 14, received: [], advance: true },
  { id: "F-1022", customer: "Distribuidora Laurel", source: "norte", sold: -30, down: 80_000, financed: 200_000, count: 2, interval: 14, received: [-15, -1] },
];
const operations = [
  { other: 290_000, expense: 555_000, label: "Compra de mercancía" },
  { other: 190_000, expense: 350_000, label: "Nómina" },
  { other: 215_000, expense: 340_000, label: "Pago a proveedores" },
  { other: 310_000, expense: 290_000, label: "Alquiler y servicios" },
];

const dateFormat = new Intl.DateTimeFormat("es-VE", { day: "numeric", month: "short", timeZone: "UTC" });
const rangeFormat = new Intl.DateTimeFormat("es-VE", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const [year, month, date] = businessDate().split("-").map(Number);
// La simulación arranca el lunes de la semana actual para que sus fechas nunca queden en el pasado.
const monday = date - (new Date(Date.UTC(year, month - 1, date)).getUTCDay() + 6) % 7;
const at = (day: number) => new Date(Date.UTC(year, month - 1, monday + day));
export const cashDate = (day: number) => dateFormat.format(at(day));
export const cashRange = `${rangeFormat.format(at(0))} – ${rangeFormat.format(at(operations.length * 7 - 1))}`;

export function cashDemo(mode: CollectionMode, delay: Delay, confirmed: boolean) {
  const sales = agreements.map(sale => {
    const provider = sources[sale.source];
    const advance = mode === "weekly" && sale.advance === true;
    const timing = summarizeTiming(advance ? [] : provider.history);
    const offset = delay === "history" ? timing.medianDays ?? 0 : Number(delay);
    const base = Math.floor(sale.financed / sale.count);
    const installments = Array.from({ length: sale.count }, (_, i) => ({
      due: sale.sold + sale.interval * (i + 1),
      gross: i === sale.count - 1 ? sale.financed - base * i : base,
    }));
    const schedule = advance ? [{ due: sale.sold + 4, gross: sale.financed }] : installments;
    const deposits = schedule.map(({ due, gross }, i) => {
      const received = sale.received[i] ?? null;
      return { id: `${sale.id}-${i}`, due, gross, net: gross - Math.round(gross * provider.fee),
        day: received ?? due + offset, settled: received != null, source: sale.source,
        label: `${advance ? "Adelanto" : `Cuota ${i + 1} de ${sale.count}`} · ${sale.id}`,
        estimated: delay !== "history" || timing.medianDays !== null };
    });
    return { ...sale, advance, deposits, installments };
  });
  const receipts = sales.flatMap(sale => sale.deposits);
  const first = receipts.filter(r => !r.settled && r.due >= 0).sort((a,b) => a.due - b.due)[0];
  if (confirmed && first) {
    first.settled = true;
    first.day = first.due;
  }
  let balance = openingCash;
  const days = Array.from({ length: operations.length * 7 }, (_, day) => {
    const op = operations[Math.floor(day / 7)];
    const deposits = receipts.filter((receipt) => receipt.day === day);
    const financed = deposits.reduce((sum, item) => sum + item.net, 0);
    const other = day % 7 === 1 ? op.other : 0;
    const expense = day % 7 === 5 ? op.expense : 0;
    balance += financed + other - expense;
    return { day, deposits, financed, other, expense, expenseLabel: op.label, balance };
  });
  const weeks = operations.map((op, index) => {
    const week = days.slice(index * 7, index * 7 + 7);
    return { start: week[0].day, end: week[6].day, financed: week.reduce((sum, row) => sum + row.financed, 0),
      other: op.other, expense: op.expense, balance: week[6].balance };
  });
  const next = receipts.filter(r => !r.settled && r.day >= 0 && r.day < days.length).sort((a,b) => a.day - b.day)[0];
  return { sales, weeks, days, next, first, timing: summarizeTiming(installmentHistory),
    shortfall: days.find((row) => row.balance < 0), finalBalance: balance };
}
