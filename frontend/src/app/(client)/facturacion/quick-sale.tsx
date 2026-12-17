"use client";

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { GettingStarted } from "../migracion/getting-started";
import { useSession } from "@/components/layout/session";
import { api, ApiError } from "@/lib/api";
import { cn, money, number } from "@/lib/utils";
import { bankMethods, banksUs, banksVe, methods } from "../cobranzas/receivables";
import { priceFor, type Customer, type Product } from "./billing";
import { emptyTerms, FinancingTermsFields, resolveTerms, termsPayload, type FinancingProvider, type Terms } from "@/components/financing-terms";

type Named = { id: string; name: string; channel: "wholesale" | "retail" };
type Item = { product: Product; quantity: number; unit_price: number; manual?: boolean };  // manual: precio cambiado a mano
type Done = { id: string; number: string; total: number; total_bs: number; financed_sale_id: string | null };
type Provider = FinancingProvider;
type Account = { name: string; currency: "USD" | "VES"; kind: "cash" | "bank" };

const usdMethods = new Set(["Efectivo USD", "Zelle"]);
const METHOD_KEY = "kortex-caja-metodo";  // la caja recuerda la última forma de pago usada en este equipo
const STORE_KEY = "kortex-caja-almacen";  // y el almacén de esta caja
const SELLER_KEY = "kortex-caja-vendedor";
const PENDING_KEY = "kortex-caja-intento";  // intento de venta enviado y aún sin respuesta

type Payment = { method: string; amount: string | null; bank: string; reference: string; received: string };
type Tender = { method: string; amount: number; bank: string | null; reference: string | null };
const newPayment = (method: string): Payment => ({ method, amount: null, bank: "", reference: "", received: "" });
const paymentMethods = methods.filter((method) => method !== "Otro");
// Mitad hacia arriba como Decimal, incluso cuando 10,075 se representa como 10,07499…
// Igual que documents.totals con Decimal: enteros exactos y mitad hacia arriba (cantidad y precio con 4 decimales, IVA con 3).
// Con números de punto flotante, un IVA de 0,0049999968 se redondeaba a 0,01 y el servidor rechazaba el total.
function exactTotals(items: { quantity: number; unit_price: number; product: { tax_rate: number } }[], discountPct = 0) {
  // Fuera de lo que admite el servidor (o 1e305, NaN…): no se calcula, se avisa y no se cobra.
  if (!Number.isFinite(discountPct) || discountPct < 0 || discountPct > 100
      || items.some((item) => ![item.quantity, item.unit_price].every((value) => Number.isFinite(value) && value >= 0 && value < 1e12)))
    return { gross: 0, discount: 0, subtotal: 0, tax: 0, total: 0, invalid: true };
  const scaled = (value: number, digits: number) => BigInt(Math.round(Number(value) * 10 ** digits));
  const halfUp = (value: bigint, divisor: bigint) => Number((2n * value + divisor) / (2n * divisor)) / 100;
  const discount = scaled(discountPct, 3);  // 100 % = 100.000 en escala 10³ (admite hasta 3 decimales en el %)
  let gross = 0n, net = 0n, taxed = 0n;
  for (const item of items) {
    const line = scaled(item.quantity, 4) * scaled(item.unit_price, 4);  // escala 10⁸
    gross += line;
    net += line * (100000n - discount);  // escala 10¹³
    taxed += line * (100000n - discount) * scaled(item.product.tax_rate, 3);  // escala 10¹⁶
  }
  const subtotal = halfUp(net, 10n ** 11n), tax = halfUp(taxed, 10n ** 16n);
  const grossTotal = halfUp(gross, 10n ** 6n);
  return { gross: grossTotal, discount: cents(grossTotal - subtotal), subtotal, tax,
           total: Math.round((subtotal + tax) * 100) / 100, invalid: false };
}

// Cantidad con la escala del servidor (4 decimales): 0,14 + 1 da 1,14 y no 1,1400000000000001.
const qty = (value: number) => Math.round(value * 10_000) / 10_000;

function cents(value: number) {
  const rounded = Math.round(Number((Math.abs(value) * 100).toFixed(6)));
  return rounded > 0 && value < 0 ? -rounded / 100 : rounded / 100;
}

function splitPayments(payments: Payment[], base: number, rate: number | null, igtf: boolean, roundingUsd = 0) {
  // Los montos escritos son antes del impuesto. La última forma cubre el saldo en su moneda.
  let bolivars = 0, converted = 0, dollars = 0;
  const rows = payments.map((payment, index) => {
    const usd = usdMethods.has(payment.method);
    const last = index === payments.length - 1;
    const singleCash = payments.length === 1 && payment.method.startsWith("Efectivo") && roundingUsd !== 0;
    const remaining = singleCash
      ? (usd ? cents(base + roundingUsd) : cents(cents((base + roundingUsd) * (rate ?? 0))))
      : usd ? cents(base - dollars - converted) : cents(cents(base - dollars) * (rate ?? 0) - bolivars);
    const automatic = last && payment.amount === null;
    const amount = automatic ? Math.max(0, remaining) : cents(Number(payment.amount));
    const previous = converted;
    if (usd) dollars += amount;
    else if (rate) {
      // Igual que quick_payments: se convierte el acumulado en Bs, sin redondear cada pago por separado.
      bolivars = cents(bolivars + amount);
      converted = cents(bolivars / rate);
    }
    return { ...payment, usd, last, automatic, amount, equivalent: usd ? amount : cents(converted - previous) };
  });
  // El IGTF se redondea una sola vez y se cobra en la última línea USD.
  const taxable = Math.max(0, cents(base - converted));
  const difference = cents(base + roundingUsd - dollars - converted);
  const tax = igtf ? cents(taxable * 0.03) : 0;
  const taxIndex = rows.map((row) => row.usd).lastIndexOf(true);
  const lines = rows.map((row, index) => {
    const applied = cents(row.amount + (index === taxIndex ? tax : 0));
    const cash = row.method.startsWith("Efectivo");
    const change = cash && row.received ? cents(Number(row.received) - applied) : null;
    const allocated = cents(row.equivalent + (index === taxIndex ? tax : 0) + (row.last ? difference : 0));
    return { ...row, applied, cash, change, allocated };
  });
  return { lines, tax, due: cents(base + tax + roundingUsd), difference, taxable };
}

// Mismo cálculo que cash_rounding_delta en operations.py: mitad hacia arriba sobre el total final.
function roundingDelta(base: number, step: number, rate: number, usd: boolean): { usd: number; bs: number } {
  if (!step || !rate) return { usd: 0, bs: 0 };
  const roundTo = (value: number) => Math.round(Number((value / step).toFixed(6))) * step;
  if (usd) {
    const rounded = cents(roundTo(base));
    return { usd: cents(rounded - base), bs: cents(rounded * rate) - cents(base * rate) };
  }
  const roundedBs = cents(roundTo(cents(base * rate)));
  return { usd: cents(cents(roundedBs / rate) - base), bs: cents(roundedBs - cents(base * rate)) };
}

// Reparte el % global por línea (3 decimales) y ajusta la línea mayor para que el subtotal redondeado cuadre al céntimo.
function distributeDiscount<T extends { quantity: number; unit_price: number; product: { tax_rate: number } }>(items: T[], pct: number) {
  if (pct <= 0 || pct >= 100 || !items.length) return items.map(item => ({ ...item, discount_pct: pct }));
  const halfUp = (value: number) => cents(value);
  const gross = halfUp(items.reduce((sum, item) => sum + item.quantity * item.unit_price, 0));
  const targetNet = halfUp(gross * (1 - pct / 100));
  const assigned = items.map(item => ({ ...item, discount_pct: Number(pct.toFixed(3)) }));
  const netOf = (rows: typeof assigned) => rows.reduce((sum, item) => sum + item.quantity * item.unit_price * (1 - item.discount_pct / 100), 0);
  if (halfUp(netOf(assigned)) !== targetNet) {
    const largest = assigned.reduce((best, item, index) => item.quantity * item.unit_price > assigned[best].quantity * assigned[best].unit_price ? index : best, 0);
    const direction = halfUp(netOf(assigned)) > targetNet ? 0.001 : -0.001;
    assigned[largest] = { ...assigned[largest], discount_pct: Math.max(0, Number((assigned[largest].discount_pct + direction).toFixed(3))) };
  }
  return assigned;
}

// Caja al detal: buscar o escanear, cobrar y listo.
export function QuickSale() {
  const { tenant } = useSession();
  const keys = useMemo(() => {
    const suffix = tenant?.id ?? "sin-empresa";
    return { method: `${METHOD_KEY}:${suffix}`, store: `${STORE_KEY}:${suffix}`, seller: `${SELLER_KEY}:${suffix}`, pending: `${PENDING_KEY}:${suffix}` };
  }, [tenant?.id]);
  const [products, setProducts] = useState<Product[]>();
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [warehouses, setWarehouses] = useState<Named[]>([]);
  const [rate, setRate] = useState<number | null>(null);
  const [warehouseId, setWarehouseId] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [salespeople, setSalespeople] = useState<string[]>([]);
  const [salesperson, setSalesperson] = useState("");
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<Item[]>([]);
  const [discountPct, setDiscountPct] = useState("");  // descuento global opcional en % (vacío = sin descuento)
  const [payments, setPayments] = useState([newPayment("Efectivo USD")]);
  const [chargeIgtf, setChargeIgtf] = useState(false);
  const [roundStep, setRoundStep] = useState("");  // paso de redondeo de efectivo (vacío = sin redondeo)
  function updatePayments(next: Payment[]) {
    if (next.length < payments.length) next[next.length - 1] = { ...next[next.length - 1], amount: null };
    if (next[0]?.method !== payments[0]?.method) setRoundStep("");
    setPayments(next);
    if (!next.some((row) => usdMethods.has(row.method))) setChargeIgtf(false);
    if (next[0].method !== payments[0].method) localStorage.setItem(keys.method, next[0].method);
  }
  function editPayment(index: number, patch: Partial<Payment>) {
    updatePayments(payments.map((row, at) => at === index ? { ...row, ...patch } : row));
  }
  const [notice, setNotice] = useState("");  // avisos del buscador, junto al campo
  const formRef = useRef<HTMLFormElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<Done>();
  const [active, setActive] = useState(0);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [providerId, setProviderId] = useState("");  // vacío: venta de contado
  const [terms, setTerms] = useState<Terms>(emptyTerms);
  const [accounts, setAccounts] = useState<Account[]>([]);  // cuentas de Tesorería: el banco se escribe con su nombre exacto
  // Venta enviada sin respuesta (se cayó la conexión o se recargó la página): se avisa antes de cobrar otra vez.
  const [pending, setPending] = useState<string | null>(null);
  const [pendingSeller, setPendingSeller] = useState<string | null>(null);
  useEffect(() => {
    const saved = JSON.parse(localStorage.getItem(keys.pending) ?? "null") as { salesperson?: string } | null;
    if (saved) {
      setPending("La última venta de esta caja quedó sin respuesta y pudo haberse registrado. Revisa Notas de entrega antes de cobrarla otra vez.");
      setPendingSeller(saved.salesperson ?? "");
    } else {
      setPending(null); setPendingSeller(null);
    }
  }, [keys.pending]);
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const saved = window.localStorage.getItem(keys.method);
    setPayments([newPayment(saved && paymentMethods.includes(saved) ? saved : "Efectivo USD")]);
    setChargeIgtf(false);
    // Ctrl+Enter cobra desde cualquier campo de la caja.
    const onKey = (event: KeyboardEvent) => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); formRef.current?.requestSubmit(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [keys.method]);
  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    setProducts(undefined);
    Promise.all([api<Product[]>("/almacen/productos", { signal }), api<Customer[]>("/facturacion/clientes", { signal }),
      api<Named[]>("/almacen/almacenes", { signal }), api<{ bcv: number | null }>("/facturacion/tasa", { signal }),
      api<Provider[]>("/facturacion/financiadoras", { signal }).catch(() => [] as Provider[]),
      api<string[]>("/facturacion/vendedores", { signal }),
      api<Account[]>("/facturacion/cuentas", { signal }).catch(() => [] as Account[])])
      .then(([productList, customerList, warehouseList, today, providerList, sellerList, accountList]) => {
        setProviders(providerList); setSalespeople(sellerList); setAccounts(accountList);
        setProducts(productList.filter((item) => item.is_active !== false)); setCustomers(customerList); // La caja vende del inventario al detal; si aún no hay almacén al detal, deja elegir cualquiera.
        const retail = tenant?.has_dual_sales_channels ? warehouseList.filter((item) => item.channel === "retail") : warehouseList;
        setWarehouses(retail.length ? retail : warehouseList);
        const saved = localStorage.getItem(keys.store);
        setWarehouseId((warehouseList.find((item) => item.id === saved) ?? retail[0] ?? warehouseList[0])?.id ?? ""); setRate(today.bcv);
        const savedSeller = localStorage.getItem(keys.seller) ?? "";
        const pendingSale = JSON.parse(localStorage.getItem(keys.pending) ?? "null") as { salesperson?: string } | null;
        if (pendingSale) setSalesperson(pendingSale.salesperson ?? "");
        else setSalesperson(sellerList.includes(savedSeller) ? savedSeller : "");
      })
      .catch((reason: Error) => { if (!signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [keys.pending, keys.seller, keys.store]);
  const customer = customers.find((item) => item.id === customerId);
  const customerRef = useRef(customer);
  customerRef.current = customer;  // lo leen las respuestas que llegan después de cambiar de cliente
  const warehouseName = warehouses.find((item) => item.id === warehouseId)?.name ?? "";
  const matches = useMemo(() => {
    const text = query.trim().toLowerCase();
    if (!text || !products) return [];
    return products.filter((item) => item.sku.toLowerCase().includes(text) || item.name.toLowerCase().includes(text)).slice(0, 8);
  }, [query, products]);
  const globalDiscount = Number(discountPct) || 0;
  const discountedItems = useMemo(() => distributeDiscount(items, globalDiscount), [items, globalDiscount]);
  const { gross, discount: discountAmount, subtotal, tax, total, invalid: invalidCart } = exactTotals(discountedItems, globalDiscount);
  const provider = providers.find((item) => item.id === providerId);
  // Con financiadora el cliente solo paga aquí la inicial que aprobó la app (si la hay); el resto lo cobra la app.
  // Igual que el servidor: la inicial se fija en USD a centavos y se pasa a Bs con la tasa de hoy.
  const financing = provider ? resolveTerms(provider, total, terms) : null;
  const downPayment = financing ? financing.down : 0;
  const paying = !provider || downPayment > 0;
  const hasUsd = paying && payments.some((row) => usdMethods.has(row.method));
  const igtf = hasUsd && chargeIgtf;
  const singleCash = !provider && payments.length === 1 && payments[0].method.startsWith("Efectivo") && rate !== null;
  const step = singleCash ? Number(roundStep) || 0 : 0;
  const baseBeforeRounding = igtf ? cents(total + cents(total * 0.03)) : total;
  const rounding = step && rate ? roundingDelta(baseBeforeRounding, step, rate, usdMethods.has(payments[0].method)) : { usd: 0, bs: 0 };
  const freeSale = !provider && total === 0 && !igtf;
  const { lines, tax: taxIgtf, due, difference, taxable } = splitPayments(freeSale ? [] : (paying ? payments : []),
    provider ? downPayment : total, rate, igtf, rounding.usd);
  // Igual que el servidor: el céntimo de tolerancia es redondeo de Bs y solo vale si hay un pago en Bs.
  const tolerance = payments.some((row) => !usdMethods.has(row.method)) ? 0.01 : 0;
  const paymentProblem = freeSale ? null
    : Math.abs(difference) > tolerance + 1e-9 ? "Revisa la suma de los pagos."
    : lines.some((line) => !(line.amount > 0)) ? "Indica un monto positivo en cada pago o quita la forma que sobra."
    : igtf && taxable <= 0 ? "Para cobrar IGTF debe quedar una parte en USD."
    : lines.some((line) => line.allocated <= 0) ? "Cada pago debe cubrir al menos un céntimo de dólar."
    : lines.some((line) => line.change !== null && line.change < 0) ? "Lo recibido en efectivo no alcanza para cobrar."
    : null;
  const available = (product: Product) => Number(product.stock[warehouseName] ?? 0);
  const short = items.filter((item) => item.quantity > available(item.product));

  function add(product: Product) {
    const index = items.findIndex((item) => item.product.id === product.id);
    const wanted = qty((index >= 0 ? items[index].quantity : 0) + 1);
    if (wanted > available(product)) {
      setNotice(`No hay suficiente ${product.name} en ${warehouseName}: quedan ${number(available(product))}.`);
      search.current?.focus();
      return;
    }
    setNotice("");
    if (index >= 0) setItems(items.map((item, at) => at === index ? { ...item, quantity: wanted } : item));
    else setItems([...items, { product, quantity: 1, unit_price: priceFor(product, customer) }]);
    setQuery("");
    search.current?.focus();
  }
  function onSearchKey(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (matches.length) setActive((active + (event.key === "ArrowDown" ? 1 : matches.length - 1)) % matches.length);
      return;
    }
    if (event.key === "Escape") { setQuery(""); return; }
    if (event.key !== "Enter") return;
    event.preventDefault();
    // Lector de código de barras: escribe el SKU y manda Enter. Si no es un SKU exacto, toma la sugerencia marcada.
    const exact = products?.find((item) => item.sku.toLowerCase() === query.trim().toLowerCase());
    const pick = exact ?? matches[active];
    if (pick) add(pick);
    else if (query.trim()) setNotice(`Ningún producto coincide con «${query.trim()}».`);
  }
  function changeCustomer(id: string) {
    setCustomerId(id);
    const next = customers.find((item) => item.id === id);
    setItems(items.map((item) => item.manual ? item : { ...item, unit_price: priceFor(item.product, next) }));
  }
  type PendingRequest = Record<string, unknown>;
  // Lo que reenviaría «Reintentar venta guardada», para que el cajero lo compare con la pantalla.
  function pendingSummary(): string {
    const request = (JSON.parse(localStorage.getItem(keys.pending) ?? "null") as { request?: PendingRequest } | null)?.request;
    if (!request) return "";
    const lines = (request.lines as { product_id: string; quantity: number; unit_price: number; discount_pct?: number }[] | undefined) ?? [];
    const names = lines.map((line) => `${number(line.quantity)} × ${products?.find((item) => item.id === line.product_id)?.name ?? "producto"} a ${money(line.unit_price)}`).join(", ");
    const who = customers.find((item) => item.id === request.customer_id)?.name ?? "Consumidor final";
    const store = warehouses.find((item) => item.id === request.warehouse_id)?.name;
    const financing = request.financing as { level: string | null; down_payment: number; installments: number; provider_ref: string | null } | null;
    const via = request.provider_id ? `${providers.find((item) => item.id === request.provider_id)?.name ?? "financiadora"}${financing ? `, inicial ${money(financing.down_payment)} en ${financing.installments} cuotas${financing.level ? ` (${financing.level})` : ""}${financing.provider_ref ? `, orden ${financing.provider_ref}` : ""}` : ""}` : "";
    const savedPayments = request.payments as Tender[] | undefined;
    const tender = savedPayments?.map((row) => [row.method, usdMethods.has(row.method) ? money(row.amount) : `Bs ${number(row.amount, 2)}`,
      row.bank, row.reference && `ref. ${row.reference}`].filter(Boolean).join(", ")).join(" · ")
      ?? [request.method, request.currency, request.bank, request.reference].filter(Boolean).join(", ");
    const savedDiscount = lines.find((line) => line.discount_pct)?.discount_pct;
    return [who, store, names, savedDiscount ? `descuento ${number(savedDiscount, 2)}%` : "", via, tender, request.igtf && "IGTF incluido", request.rate ? `tasa ${number(request.rate, 4)}` : ""].filter(Boolean).join(" · ");
  }
  // Otra pestaña de la misma caja pudo guardar otro intento: solo se borra si sigue siendo el que respondió.
  function clearPending(attempt: string) {
    const saved = JSON.parse(localStorage.getItem(keys.pending) ?? "null") as { attempt?: string } | null;
    if (saved && saved.attempt !== attempt) return;
    localStorage.removeItem(keys.pending); setPending(null); setPendingSeller(null);
  }
  function finishSale(result: Done, attempt: string) {
    clearPending(attempt);
    setDone(result); setItems([]); setDiscountPct(""); setRoundStep(""); setPayments([newPayment(payments[0].method)]); setChargeIgtf(false); setCustomerId(""); setProviderId(""); setTerms(emptyTerms);
    api<Product[]>("/almacen/productos").then((list) => setProducts(list.filter((product) => product.is_active !== false))).catch(() => undefined);
  }
  // El servidor revisó el intento y rechazó la venta (stock, datos, tasa o total cambiados): no quedó nada registrado.
  // Se descarta el intento y se cargan la tasa y los precios vigentes para que el cajero revise antes de cobrar.
  function rejected(attempt: string) {
    clearPending(attempt);
    api<{ bcv: number | null }>("/facturacion/tasa").then((today) => setRate(today.bcv)).catch(() => undefined);
    // Los niveles de la financiadora pudieron cambiar (check_level rechazó la venta): se recargan para marcar el nivel viejo.
    api<Provider[]>("/facturacion/financiadoras").then(setProviders).catch(() => undefined);
    // El carrito toma el IVA y el precio vigentes con el cliente elegido al llegar la respuesta; un precio escrito a mano se respeta.
    api<Product[]>("/almacen/productos").then((list) => {
      const active = list.filter((product) => product.is_active !== false);
      setProducts(active);
      setItems((current) => current.flatMap((item) => {
        const fresh = active.find((product) => product.id === item.product.id);
        if (!fresh) return [];  // desactivado mientras tanto: sale del carrito
        return [{ ...item, product: fresh, unit_price: item.manual ? item.unit_price : priceFor(fresh, customerRef.current) }];
      }));
    }).catch(() => undefined);
  }
  async function retryPending() {
    if (busy) return;
    const saved = JSON.parse(localStorage.getItem(keys.pending) ?? "null") as { request?: PendingRequest } | null;
    if (!saved?.request) { setError("Este intento anterior no guardó el cuerpo completo. Revisa Notas de entrega antes de volver a cobrar."); return; }
    setBusy(true); setError("");
    try {
      finishSale(await api<Done>("/facturacion/venta-rapida", { method: "POST", body: JSON.stringify(saved.request) }), String(saved.request.attempt_id));
    } catch (reason) {
      const status = reason instanceof ApiError ? reason.status : 0;
      if (status === 400 || status === 404 || status === 422) rejected(String(saved.request.attempt_id));
      else setPending("La venta sigue pendiente. Puedes reintentar el cuerpo guardado o revisar Notas de entrega.");
      setError((reason as Error).message);
    } finally { setBusy(false); }
  }
  async function charge(event: FormEvent) {
    event.preventDefault();
    if (busy) return;  // Ctrl+Enter repetido no cobra dos veces
    // La venta tal como se ve en pantalla (carrito, precios, cliente, forma de pago y condiciones de la financiadora).
    const fresh = {
      customer_id: customerId || null, warehouse_id: warehouseId, salesperson: salesperson || null, provider_id: providerId || null,
      rate,  // el servidor rechaza el cobro si la tasa BCV ya no es la que vio el cajero
      total,  // y si el total en USD ya no es el que vio (y copió a la financiadora)
      financing: provider ? termsPayload(provider, total, terms) : null,
      cash_rounding: step || undefined,
      igtf: igtf && !freeSale, payments: freeSale ? [] : lines.map(({ method, applied, bank, reference }) => ({
        method, amount: applied, bank: bankMethods.has(method) ? bank.trim() : null, reference: reference.trim() || null,
      })),
      lines: discountedItems.map((item) => ({ product_id: item.product.id, quantity: item.quantity, unit_price: item.unit_price, discount_pct: item.discount_pct })) };
    // El orden no cambia la venta, pero al reintentar se reenvía el orden original de la cuota 0.
    const signature = JSON.stringify({ ...fresh, payments: fresh.payments.map((row) => JSON.stringify(row)).sort() });
    const saved = JSON.parse(localStorage.getItem(keys.pending) ?? "null") as { attempt: string; signature: string; salesperson?: string; request?: PendingRequest } | null;
    // Cobrar de nuevo solo reintenta si la pantalla muestra exactamente la venta pendiente; si algo cambió, se usa «Reintentar venta guardada».
    const retrying = saved?.signature === signature;
    if (saved && !retrying) {
      setPending("Hay una venta pendiente con otros datos. Usa «Reintentar venta guardada» o revisa Notas de entrega antes de cobrar algo distinto.");
      setError("Lo que ves en pantalla no es la venta pendiente: no se cobró."); return;
    }
    if (!retrying) {
      if (!items.length) { setError("Agrega al menos un producto."); return; }
      if (invalidCart) { setError("Revisa las cantidades y los precios: hay un valor fuera de rango."); return; }
      if (short.length) { setError("Hay productos sin existencia suficiente en este almacén."); return; }
      if (paymentProblem) { setError(paymentProblem); return; }
      if (fresh.payments.some((row) => bankMethods.has(row.method) && !row.bank)) { setError("Indica el banco de cada pago bancario."); return; }
      if (financing?.problem) { setError(financing.problem); return; }
    }
    setBusy(true); setError("");
    const attempt = retrying && saved ? saved.attempt : crypto.randomUUID();
    const sentSalesperson = fresh.salesperson ?? "";
    const request = retrying && saved?.request ? saved.request : { ...fresh, attempt_id: attempt };
    localStorage.setItem(keys.pending, JSON.stringify({ attempt, signature, salesperson: sentSalesperson, request }));
    setPendingSeller(sentSalesperson);
    try {
      finishSale(await api<Done>("/facturacion/venta-rapida", { method: "POST", body: JSON.stringify(request) }), attempt);
    } catch (reason) {
      const message = (reason as Error).message;
      const status = reason instanceof ApiError ? reason.status : 0;
      if (status === 409) {
        setPending("Este carrito ya fue registrado con otros datos o ya está cobrado. Revisa Notas de entrega antes de volver a cobrar.");
      } else if (status === 400 || status === 404 || status === 422) {
        rejected(attempt);
      } else if (status === 401 || status === 403) {
        // la sesión venció antes de que el servidor viera el intento: la venta original pudo quedar hecha
        setPending("Tu sesión venció y la venta pudo haberse registrado. Vuelve a entrar y reintenta el mismo carrito (no se cobra dos veces) o revisa Notas de entrega.");
      } else setPending("No hubo respuesta clara del servidor: la venta pudo registrarse. Reintenta el cuerpo guardado o revisa Notas de entrega.");
      setError(message);
    } finally { setBusy(false); search.current?.focus(); }
  }

  if (!products) return <main className="workspace">{error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Abriendo caja…" />}</main>;
  return <main className="workspace grid gap-5 xl:grid-cols-[3fr_2fr]">
    <GettingStarted key={done?.id} className="xl:col-span-2" />
    {pending && <div role="alert" className="notice-error flex flex-wrap items-center justify-between gap-3 xl:col-span-2">{pending}
      {pendingSeller !== null && <strong>Vendedor del intento: {pendingSeller || "Sin asignar"}.</strong>}
      {pendingSummary() && <span className="w-full text-sm">Venta guardada: {pendingSummary()}.</span>}
      <span className="flex flex-wrap gap-2"><Button variant="outline" disabled={busy} onClick={retryPending}>{busy ? "Reintentando…" : "Reintentar venta guardada"}</Button><Link className="font-semibold underline" href="/facturacion/entregas">Ver notas de entrega</Link>
        <button type="button" className="font-semibold underline" onClick={() => { localStorage.removeItem(keys.pending); setPending(null); setPendingSeller(null); }}>Ya revisé</button></span></div>}
    <Card className="grid content-start gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2>Venta rápida</h2>
        <label className="field-label">Almacén<select className="field" value={warehouseId} onChange={(event) => { setWarehouseId(event.target.value); localStorage.setItem(keys.store, event.target.value); }}>
          {warehouses.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      </div>
      <div className="relative">
        <label className="field-label">Producto o código<input ref={search} autoFocus className="field" value={query} placeholder="Escanea o escribe SKU o nombre"
          role="combobox" aria-expanded={matches.length > 0 && !notice} aria-controls="quick-sale-options" aria-autocomplete="list"
          aria-activedescendant={matches[active] ? `quick-option-${matches[active].id}` : undefined}
          aria-describedby="quick-sale-notice"
          onChange={(event) => { setQuery(event.target.value); setActive(0); setNotice(""); }} onKeyDown={onSearchKey} /></label>
        {matches.length > 0 && !notice && <ul id="quick-sale-options" role="listbox" aria-label="Productos" className="absolute z-10 mt-1 w-full overflow-hidden rounded-xl border border-line bg-white shadow-lg">
          {matches.map((product, index) => <li key={product.id} id={`quick-option-${product.id}`} role="option" aria-selected={index === active}
            className={cn("flex cursor-pointer justify-between gap-3 px-3 py-2 text-sm", index === active ? "bg-brand-soft" : "hover:bg-canvas", available(product) <= 0 && "text-muted")}
            onMouseEnter={() => setActive(index)} onMouseDown={(event) => { event.preventDefault(); add(product); }}>
            <span><b>{product.sku}</b> · {product.name}</span>
            <span className={cn("whitespace-nowrap", available(product) <= 0 ? "font-semibold text-crimson" : "text-muted")}>
              {money(priceFor(product, customer))} · {available(product) > 0 ? `${number(available(product))} disp.` : "agotado"}</span></li>)}</ul>}
        <p id="quick-sale-notice" role={notice ? "alert" : undefined} className={cn("mt-1 text-xs", notice ? "font-semibold text-crimson" : "text-muted max-sm:hidden")}>
          {notice || "↑ ↓ para elegir · Enter para agregar · Esc para limpiar · Ctrl+Enter para cobrar"}</p>
      </div>
      {items.length ? <div className="overflow-x-auto"><table className="data-table max-sm:block">
        <thead className="max-sm:hidden"><tr><th>Producto</th><th className="text-right">Cant.</th><th className="text-right">Precio</th><th className="text-right">Con IVA</th><th><span className="sr-only">Quitar</span></th></tr></thead>
        <tbody className="max-sm:block">{items.map((item, index) => <tr key={item.product.id}
          className="max-sm:mb-2 max-sm:grid max-sm:grid-cols-[1fr_1fr_auto] max-sm:items-end max-sm:gap-2 max-sm:rounded-xl max-sm:border max-sm:border-line max-sm:p-2 max-sm:[&>td]:border-0 max-sm:[&>td]:p-0">
          <td className="max-sm:col-span-3"><b>{item.product.sku}</b> · {item.product.name}
            {item.quantity > available(item.product) && <small className="block font-semibold text-crimson">Solo hay {number(available(item.product))} en {warehouseName}</small>}</td>
          <td data-label="Cantidad" className="text-right max-sm:text-left max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><input className="field w-20 text-right max-sm:w-full" type="number" min="0.01" max={available(item.product)} step="any" aria-label={`Cantidad de ${item.product.name}`} value={item.quantity}
            onChange={(event) => setItems(items.map((row, at) => at === index ? { ...row, quantity: qty(Number(event.target.value)) } : row))} /></td>
          <td data-label="Precio" className="text-right max-sm:text-left max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><input className="field w-24 text-right max-sm:w-full" type="number" min="0" step="0.01" aria-label={`Precio de ${item.product.name}`} value={item.manual ? item.unit_price : item.unit_price.toFixed(2)}
            onChange={(event) => setItems(items.map((row, at) => at === index ? { ...row, unit_price: Number(event.target.value), manual: true } : row))} /></td>
          <td className="text-right whitespace-nowrap max-sm:order-last max-sm:col-span-2 max-sm:text-left max-sm:font-semibold">
            {globalDiscount > 0 && <small className="block font-normal text-muted line-through">{money(cents(item.quantity * item.unit_price * (1 + item.product.tax_rate / 100)))}</small>}
            {money(cents(item.quantity * item.unit_price * (1 - (discountedItems[index]?.discount_pct ?? 0) / 100) * (1 + item.product.tax_rate / 100)))}</td>
          <td><Button variant="ghost" aria-label={`Quitar ${item.product.name}`} onClick={() => setItems(items.filter((_, at) => at !== index))}>✕</Button></td>
        </tr>)}</tbody></table></div> : <p className="empty">Escanea o busca un producto para empezar.</p>}
    </Card>
    <Card className="grid min-w-0 content-start gap-3">
      <form ref={formRef} className="grid min-w-0 gap-3" onSubmit={charge}>
        <label className="field-label">Cliente<select className="field" value={customerId} onChange={(event) => changeCustomer(event.target.value)}>
          <option value="">Consumidor final</option>
          {customers.filter((item) => item.name !== "Consumidor final").map((item) => <option key={item.id} value={item.id}>{item.name}{tenant?.has_dual_sales_channels && item.price_list === "wholesale" ? " · mayor" : ""}</option>)}</select></label>
        <label className="field-label">Vendedor<select className="field" value={salesperson} disabled={pendingSeller !== null} onChange={(event) => { setSalesperson(event.target.value); localStorage.setItem(keys.seller, event.target.value); }}>
          {pendingSeller && !salespeople.includes(pendingSeller) && <option value={pendingSeller}>{pendingSeller}</option>}
          <option value="">Sin asignar</option>{salespeople.map((name) => <option key={name} value={name}>{name}</option>)}</select>
          {pendingSeller !== null && <small className="text-xs text-muted">Bloqueado hasta resolver el intento pendiente.</small>}</label>
        <div className="grid gap-1 rounded-xl bg-canvas p-3">
          <div className="flex items-end justify-between gap-3">
            <label className="field-label w-36 text-xs">Descuento global %<input className="field text-right" type="number" min="0" max="100" step="0.01"
              inputMode="decimal" placeholder="0" aria-label="Descuento global porcentaje" value={discountPct} onChange={(event) => setDiscountPct(event.target.value)} /></label>
            {discountAmount > 0 && <div className="grid gap-0.5 text-right text-sm"><span>Subtotal {money(gross)}</span>
              <span className="font-semibold text-primary">Descuento −{money(discountAmount)}</span></div>}
          </div>
          <div className="flex justify-between text-sm"><span>Total con IVA</span><span>{money(total)}</span></div>
          {igtf && !freeSale && <div className="flex justify-between text-sm"><span>IGTF 3 % {provider && "de la parte en USD de la inicial"}</span><span>{money(taxIgtf)}</span></div>}
          {rounding.usd !== 0 && <div className="flex justify-between text-sm"><span>Ajuste por redondeo</span><span>{money(rounding.usd)} (Bs {number(rounding.bs, 2)})</span></div>}
          <div className="flex flex-wrap justify-between text-lg font-bold"><span>{provider ? "A cobrar hoy (inicial)" : "A cobrar"}</span><span>{money(due)}</span></div>
          <div className="flex flex-wrap justify-between text-lg font-bold text-primary"><span>En Bs</span><span>{rate ? `Bs ${number(rounding.bs ? cents(baseBeforeRounding * rate) + rounding.bs : cents(due * rate), 2)}` : "—"}</span></div>
          <p className="text-xs text-muted">{rate ? `Tasa BCV ${number(rate, 4)} Bs/USD` : "No hay tasa BCV de hoy."}</p>
        </div>
        {providers.length > 0 && <fieldset className="grid gap-2"><legend className="field-label mb-1">Tipo de venta</legend>
          <div className="flex flex-wrap gap-2">
            <Button variant={!provider ? "default" : "outline"} aria-pressed={!provider} onClick={() => { setProviderId(""); setChargeIgtf(false); }}>De contado</Button>
            {providers.map((item) => <Button key={item.id} variant={providerId === item.id ? "default" : "outline"} aria-pressed={providerId === item.id}
              onClick={() => { setProviderId(item.id); setChargeIgtf(false); setTerms(emptyTerms); }}>{item.name}</Button>)}</div></fieldset>}
        {provider ? <>
          <p className="rounded-xl bg-brand-soft p-3 text-sm">Crea la orden por <b>{money(total)}</b> en {provider.name} y copia aquí lo que aprobó.</p>
          <FinancingTermsFields idPrefix="caja" provider={provider} total={total} rate={rate} terms={terms} onChange={(next) => { setTerms(next); if (!resolveTerms(provider, total, next).down) setChargeIgtf(false); }} />
          <p className="text-xs text-muted">{downPayment > 0 ? "Aquí solo cobras la inicial." : "No se cobra nada en caja."} Las cuotas se siguen en Ventas financiadas.</p>
        </> : null}
        {freeSale && items.length > 0 && <p className="rounded-xl bg-brand-soft p-3 text-sm">Venta bonificada (100 % de descuento): se registra sin cobro.</p>}
        {paying && !freeSale && <fieldset className="grid min-w-0 gap-3">
          <legend className="field-label mb-1">{provider ? "Forma de pago de la inicial" : "Forma de pago"}</legend>
          <label className={cn("flex items-center gap-2 text-sm font-semibold", !hasUsd && "text-muted")}>
            <input type="checkbox" className="size-4 accent-primary" checked={igtf} disabled={!hasUsd} onChange={(event) => setChargeIgtf(event.target.checked)} />
            Cobrar IGTF (3 %)
          </label>
          {lines.map(({ method, usd, cash, bank, reference, received, amount, applied, change, last, automatic }, index) => {
            const currency = usd ? "USD" : "Bs";
            const format = (value: number) => usd ? money(value) : `Bs ${number(value, 2)}`;
            const banks = accounts.filter((item) => item.kind === "bank" && item.currency === (usd ? "USD" : "VES"));
            const listId = `kortex-quick-banks-${index}`;
            return <fieldset key={index} aria-label={`Pago ${index + 1}`} className="grid min-w-0 gap-2 rounded-xl border border-line p-3">
              {lines.length > 1 && <div className="flex items-center justify-between text-sm font-semibold">
                Pago {index + 1}
                <Button variant="ghost" aria-label={`Quitar pago ${index + 1}`} onClick={() => updatePayments(payments.filter((_, at) => at !== index))}>Quitar</Button>
              </div>}
              <div className="flex flex-wrap gap-2">{paymentMethods.map((item) => <Button key={item} variant={method === item ? "default" : "outline"}
                aria-pressed={method === item} onClick={() => {
                  if (item !== method) editPayment(index, { ...newPayment(item), amount: usd === usdMethods.has(item) ? payments[index].amount : null });
                }}>{item}</Button>)}</div>
              <label className="field-label min-w-0">Monto {currency}{igtf && usd ? " sin IGTF" : ""}{automatic && " · automático"}
                <input className="field min-w-0 text-right" type="number" min="0.01" step="0.01" inputMode="decimal"
                  required value={automatic ? amount.toFixed(2) : payments[index].amount ?? ""} onFocus={(event) => event.target.select()}
                  onChange={(event) => editPayment(index, { amount: event.target.value })} />
              </label>
              {last && !automatic && <Button variant="ghost" onClick={() => editPayment(index, { amount: null })}>Completar saldo</Button>}
              {applied > amount && <p className="text-right text-sm font-semibold text-primary">Con IGTF: {money(applied)}</p>}
              {bankMethods.has(method) && <label className="field-label min-w-0">{usd ? "Cuenta Zelle que recibió" : "Banco donde entró el pago"}
                <input className="field min-w-0" list={listId} maxLength={80} value={bank} onChange={(event) => editPayment(index, { bank: event.target.value })} required />
                <datalist id={listId}>{(banks.length ? banks.map((item) => item.name) : usd ? banksUs : banksVe).map((item) => <option key={item} value={item} />)}</datalist>
              </label>}
              {cash ? <>
                {singleCash && <label className="field-label min-w-0">Redondeo de efectivo<select className="field" aria-label="Paso de redondeo de efectivo"
                  value={roundStep} onChange={(event) => setRoundStep(event.target.value)}>
                  <option value="">Sin redondeo</option>
                  {usd ? <><option value="0.05">Al múltiplo de $0,05</option><option value="0.1">Al múltiplo de $0,10</option><option value="0.5">Al múltiplo de $0,50</option></>
                    : <><option value="1">A bolívares enteros (Bs 1)</option><option value="5">Al múltiplo de Bs 5</option><option value="10">Al múltiplo de Bs 10</option></>}
                </select></label>}
                <div className="grid gap-2 sm:grid-cols-2">
                  <label className="field-label min-w-0">Recibido {currency}<input className="field min-w-0 text-right" type="number" min="0" step="0.01" inputMode="decimal"
                    value={received} onChange={(event) => editPayment(index, { received: event.target.value })} placeholder={number(applied, 2)} /></label>
                  <div className="field-label min-w-0">Vuelto<p className={cn("field flex items-center justify-end font-bold", change != null && change < 0 && "text-crimson")} aria-live="polite">
                    {change == null ? "—" : change < 0 ? `Faltan ${format(-change)}` : format(change)}</p></div>
                </div></>
                : <label className="field-label min-w-0">Referencia<input className="field min-w-0" value={reference} maxLength={80} onChange={(event) => editPayment(index, { reference: event.target.value })} /></label>}
            </fieldset>;
          })}
          {payments.length < 6 && <Button variant="outline" onClick={() => updatePayments([...payments, newPayment(lines[lines.length - 1].usd ? "Pago móvil" : "Efectivo USD")])}>
            Agregar otra forma de pago
          </Button>}
          <div role="status" className="grid gap-1 text-sm">
            {rate && difference !== 0 && <strong>{difference > 0 ? "Falta" : "Sobra"} {money(Math.abs(difference))} · Bs {number(cents(Math.abs(difference) * rate), 2)}</strong>}
            {items.length > 0 && paymentProblem && <p className="text-crimson">{paymentProblem}</p>}
          </div>
        </fieldset>}
        {error && <p role="alert" className="notice-error">{error}</p>}
        {done && <p role="status" className="notice-ok">Venta {done.number} {done.financed_sale_id ? "financiada" : "cobrada"}: {money(done.total)} (Bs {number(done.total_bs, 2)}).{" "}
          <Link className="font-semibold underline" href={`/facturacion/entregas?doc=${done.id}`}>Ver o imprimir</Link></p>}
        <Button type="submit" disabled={busy || !items.length || !rate || !warehouseId || short.length > 0 || Boolean(paymentProblem) || Boolean(financing?.problem)}>
          {busy ? "Guardando…" : freeSale ? "Registrar venta bonificada" : provider && !paying ? `Registrar venta con ${provider.name}`
            : `${provider ? "Cobrar inicial" : "Cobrar"} ${!hasUsd && rate ? `Bs ${number(rounding.bs ? cents(baseBeforeRounding * rate) + rounding.bs : cents(due * rate), 2)}` : money(due)}${provider ? ` y registrar con ${provider.name}` : ""}`}</Button>
      </form>
    </Card>
  </main>;
}
