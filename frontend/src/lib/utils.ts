import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function money(value: unknown, currency = "USD", compact = false) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  const amount = Number(value);
  // es-VE escribe «$-50,00»; el signo va delante: «-$50,00».
  // El signo sale del monto ya redondeado: una fracción de céntimo negativa no se muestra como «-$0,00».
  return (Math.round(amount * 100) < 0 ? "-" : "") + new Intl.NumberFormat("es-VE", {
    style: "currency", currency, currencyDisplay: currency === "USD" ? "narrowSymbol" : "code", notation: compact ? "compact" : "standard",
    maximumFractionDigits: compact ? 1 : 2, minimumFractionDigits: compact ? 0 : 2,
  }).format(Math.abs(amount));
}

export function number(value: unknown, digits = 0) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return new Intl.NumberFormat("es-VE", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(Number(value));
}

// Descuento con la precisión de la columna (hasta 3 decimales): 0,004 % no se muestra como 0,00 %.
export function discountText(value: unknown) {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return "—";
  return `${number(amount, Math.abs(amount * 100 - Math.round(amount * 100)) > 1e-6 ? 3 : 2)}%`;
}

export function localDate(iso: string) {
  return new Intl.DateTimeFormat("es-VE", { dateStyle: "medium", timeZone: "UTC" }).format(new Date(`${iso.slice(0, 10)}T12:00:00Z`));
}

export function businessDate() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Caracas" }).format(new Date());
}
