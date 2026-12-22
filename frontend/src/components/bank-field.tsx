"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export type TillAccount = { name: string; currency: "USD" | "VES"; kind: string };

export function useTillAccounts() {
  const [accounts, setAccounts] = useState<TillAccount[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    api<TillAccount[]>("/facturacion/cuentas", { signal: controller.signal }).then(setAccounts).catch(() => undefined);
    return () => controller.abort();
  }, []);
  return accounts;
}

// Con cuentas en Caja y bancos el cobro debe caer en una de ellas, así que se elige; sin cuentas, se escribe el banco.
export function BankField({ accounts, currency, value, suggestions, listId, className = "field min-w-0", onChange }: {
  accounts: TillAccount[]; currency: "USD" | "VES"; value: string; suggestions: string[]; listId: string; className?: string; onChange: (value: string) => void;
}) {
  const banks = accounts.filter((item) => item.kind === "bank" && item.currency === currency);
  const only = banks.length === 1 ? banks[0].name : "";
  useEffect(() => { if (only && !value) onChange(only); });
  if (!banks.length) return <>
    <input className={className} list={listId} required maxLength={80} value={value} onChange={(event) => onChange(event.target.value)} />
    <datalist id={listId}>{suggestions.map((name) => <option key={name} value={name} />)}</datalist></>;
  return <select className={className} required value={value} onChange={(event) => onChange(event.target.value)}>
    <option value="" disabled>Elige la cuenta</option>
    {value && !banks.some((item) => item.name === value) && <option value={value}>{value} (no está en Caja y bancos)</option>}
    {banks.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}</select>;
}
