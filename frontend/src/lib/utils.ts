import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function money(value: unknown, currency = "USD", compact = false) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return new Intl.NumberFormat("es-VE", {
    style: "currency", currency, currencyDisplay: currency === "USD" ? "narrowSymbol" : "code", notation: compact ? "compact" : "standard",
    maximumFractionDigits: compact ? 1 : 2, minimumFractionDigits: compact ? 0 : 2,
  }).format(Number(value));
}

export function number(value: unknown, digits = 0) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return new Intl.NumberFormat("es-VE", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(Number(value));
}

export function localDate(iso: string) {
  return new Intl.DateTimeFormat("es-VE", { dateStyle: "medium", timeZone: "UTC" }).format(new Date(`${iso.slice(0, 10)}T12:00:00Z`));
}

export function businessDate() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Caracas" }).format(new Date());
}
