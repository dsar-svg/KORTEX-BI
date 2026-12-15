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

// Caja al detal: buscar o escanear, cobrar y listo. Crea la nota de entrega confirmada, descuenta inventario y registra el cobro.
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
  const [method, setMethodState] = useState("Efectivo USD");
  const setMethod = (value: string) => { setMethodState(value); window.localStorage.setItem(keys.method, value); };
  const [notice, setNotice] = useState("");  // avisos del buscador, junto al campo
  const formRef = useRef<HTMLFormElement>(null);
  const [bank, setBank] = useState("");
  const [reference, setReference] = useState("");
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
  const [received, setReceived] = useState("");
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const saved = window.localStorage.getItem(keys.method);
    if (saved && methods.includes(saved)) setMethodState(saved);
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
        const retail = warehouseList.filter((item) => item.channel === "retail");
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
  const warehouseName = warehouses.find((item) => item.id === warehouseId)?.name ?? "";
  const matches = useMemo(() => {
    const text = query.trim().toLowerCase();
    if (!text || !products) return [];
    return products.filter((item) => item.sku.toLowerCase().includes(text) || item.name.toLowerCase().includes(text)).slice(0, 8);
  }, [query, products]);
  // Redondeo a céntimos «mitad hacia arriba» como Decimal en el servidor: 10,075 → 10,08 aunque el binario guarde 10,07499…
  const cents = (value: number) => Math.round(Number((value * 100).toFixed(6))) / 100;
  const subtotal = cents(items.reduce((sum, item) => sum + item.quantity * item.unit_price, 0));
  const tax = cents(items.reduce((sum, item) => sum + item.quantity * item.unit_price * item.product.tax_rate / 100, 0));
  const total = subtotal + tax;
  const provider = providers.find((item) => item.id === providerId);
  // Con financiadora el cliente solo paga aquí la inicial que aprobó la app (si la hay); el resto lo cobra la app.
  // Igual que el servidor: la inicial se fija en USD a centavos y se pasa a Bs con la tasa de hoy.
  const financing = provider ? resolveTerms(provider, total, terms) : null;
  const downPayment = financing ? financing.down : 0;
  const downBs = rate ? cents(downPayment * rate) : 0;
  const paying = !provider || downPayment > 0;
  const usd = paying && usdMethods.has(method);
  const igtf = usd && !provider ? cents(total * 0.03) : 0;
  const due = cents(total + igtf); // igual que el servidor: USD a centavos y luego a Bs
  const dueBs = rate ? cents(due * rate) : null;
  const available = (product: Product) => Number(product.stock[warehouseName] ?? 0);
  const short = items.filter((item) => item.quantity > available(item.product));
  const cash = paying && method.startsWith("Efectivo");
  const charged = provider ? downPayment : due;  // lo que se cobra en caja, en USD
  const owed = usd ? cents(charged) : provider ? downBs : rate ? cents(charged * rate) : 0;
  const change = received ? Number(received) - owed : null;

  function add(product: Product) {
    const index = items.findIndex((item) => item.product.id === product.id);
    const wanted = (index >= 0 ? items[index].quantity : 0) + 1;
    if (wanted > available(product)) {
      setNotice(`No hay suficiente ${product.name} en ${warehouseName}: quedan ${number(available(product))}.`);
      search.current?.focus();
      return;
    }
    setNotice("");
    if (index >= 0) setItems(items.map((item, at) => at === index ? { ...item, quantity: item.quantity + 1 } : item));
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
    const lines = (request.lines as { product_id: string; quantity: number; unit_price: number }[] | undefined) ?? [];
    const names = lines.map((line) => `${number(line.quantity)} × ${products?.find((item) => item.id === line.product_id)?.name ?? "producto"} a ${money(line.unit_price)}`).join(", ");
    const who = customers.find((item) => item.id === request.customer_id)?.name ?? "Consumidor final";
    const store = warehouses.find((item) => item.id === request.warehouse_id)?.name;
    const financing = request.financing as { level: string | null; down_payment: number; installments: number; provider_ref: string | null } | null;
    const via = request.provider_id ? `${providers.find((item) => item.id === request.provider_id)?.name ?? "financiadora"}${financing ? `, inicial ${money(financing.down_payment)} en ${financing.installments} cuotas${financing.level ? ` (${financing.level})` : ""}${financing.provider_ref ? `, orden ${financing.provider_ref}` : ""}` : ""}` : "";
    const tender = request.method ? [`${request.method} en ${request.currency}`, request.bank, request.reference && `ref. ${request.reference}`].filter(Boolean).join(", ") : "";
    return [who, store, names, via, tender, request.rate ? `tasa ${number(request.rate, 4)}` : ""].filter(Boolean).join(" · ");
  }
  function finishSale(result: Done) {
    localStorage.removeItem(keys.pending); setPending(null); setPendingSeller(null);
    setDone(result); setItems([]); setReference(""); setCustomerId(""); setReceived(""); setProviderId(""); setTerms(emptyTerms);
    api<Product[]>("/almacen/productos").then(setProducts).catch(() => undefined);
  }
  async function retryPending() {
    if (busy) return;
    const saved = JSON.parse(localStorage.getItem(keys.pending) ?? "null") as { request?: PendingRequest } | null;
    if (!saved?.request) { setError("Este intento anterior no guardó el cuerpo completo. Revisa Notas de entrega antes de volver a cobrar."); return; }
    setBusy(true); setError("");
    try {
      finishSale(await api<Done>("/facturacion/venta-rapida", { method: "POST", body: JSON.stringify(saved.request) }));
    } catch (reason) {
      setPending("La venta sigue pendiente. Puedes reintentar el cuerpo guardado o revisar Notas de entrega.");
      setError((reason as Error).message);
    } finally { setBusy(false); }
  }
  async function charge(event: FormEvent) {
    event.preventDefault();
    if (busy) return;  // Ctrl+Enter repetido no cobra dos veces
    // La venta tal como se ve en pantalla (carrito, precios, cliente, forma de pago y condiciones de la financiadora).
    const fresh = {
      customer_id: customerId || null, warehouse_id: warehouseId, salesperson: salesperson || null, currency: usd ? "USD" : "VES", provider_id: providerId || null,
      rate,  // el servidor rechaza el cobro si la tasa BCV ya no es la que vio el cajero
      financing: provider ? termsPayload(provider, total, terms) : null,
      method: paying ? method : null, bank: paying && bankMethods.has(method) ? bank.trim() : null, reference: paying ? reference.trim() || null : null,
      lines: items.map((item) => ({ product_id: item.product.id, quantity: item.quantity, unit_price: item.unit_price })) };
    const signature = JSON.stringify(fresh);
    const saved = JSON.parse(localStorage.getItem(keys.pending) ?? "null") as { attempt: string; signature: string; salesperson?: string; request?: PendingRequest } | null;
    // Cobrar de nuevo solo reintenta si la pantalla muestra exactamente la venta pendiente; si algo cambió, se usa «Reintentar venta guardada».
    const retrying = saved?.signature === signature;
    if (saved && !retrying) {
      setPending("Hay una venta pendiente con otros datos. Usa «Reintentar venta guardada» o revisa Notas de entrega antes de cobrar algo distinto.");
      setError("Lo que ves en pantalla no es la venta pendiente: no se cobró."); return;
    }
    if (!retrying) {
      if (!items.length) { setError("Agrega al menos un producto."); return; }
      if (short.length) { setError("Hay productos sin existencia suficiente en este almacén."); return; }
      if (change != null && change < 0) { setError("Lo recibido no alcanza para cobrar."); return; }
      if (paying && bankMethods.has(method) && !bank.trim()) { setError("Indica el banco donde entró el pago."); return; }
      if (financing?.problem) { setError(financing.problem); return; }
    }
    setBusy(true); setError("");
    const attempt = retrying && saved ? saved.attempt : crypto.randomUUID();
    const sentSalesperson = fresh.salesperson ?? "";
    const request = { ...fresh, attempt_id: attempt };
    localStorage.setItem(keys.pending, JSON.stringify({ attempt, signature, salesperson: sentSalesperson, request }));
    setPendingSeller(sentSalesperson);
    try {
      finishSale(await api<Done>("/facturacion/venta-rapida", { method: "POST", body: JSON.stringify(request) }));
    } catch (reason) {
      const message = (reason as Error).message;
      const status = reason instanceof ApiError ? reason.status : 0;
      if (status === 409) {
        setPending("Este carrito ya fue registrado con otros datos o ya está cobrado. Revisa Notas de entrega antes de volver a cobrar.");
      } else if (status === 400 || status === 404 || status === 422) {
        // el servidor revisó el intento y rechazó la venta (stock, datos, tasa cambiada): no quedó nada registrado
        localStorage.removeItem(keys.pending); setPendingSeller(null);
        api<{ bcv: number | null }>("/facturacion/tasa").then((today) => setRate(today.bcv)).catch(() => undefined);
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
            onChange={(event) => setItems(items.map((row, at) => at === index ? { ...row, quantity: Number(event.target.value) } : row))} /></td>
          <td data-label="Precio" className="text-right max-sm:text-left max-sm:before:mb-1 max-sm:before:block max-sm:before:text-xs max-sm:before:text-muted max-sm:before:content-[attr(data-label)]"><input className="field w-24 text-right max-sm:w-full" type="number" min="0" step="0.01" aria-label={`Precio de ${item.product.name}`} value={item.manual ? item.unit_price : item.unit_price.toFixed(2)}
            onChange={(event) => setItems(items.map((row, at) => at === index ? { ...row, unit_price: Number(event.target.value), manual: true } : row))} /></td>
          <td className="text-right whitespace-nowrap max-sm:order-last max-sm:col-span-2 max-sm:text-left max-sm:font-semibold">{money(item.quantity * item.unit_price * (1 + item.product.tax_rate / 100))}</td>
          <td><Button variant="ghost" aria-label={`Quitar ${item.product.name}`} onClick={() => setItems(items.filter((_, at) => at !== index))}>✕</Button></td>
        </tr>)}</tbody></table></div> : <p className="empty">Escanea o busca un producto para empezar.</p>}
    </Card>
    <Card className="grid content-start gap-3">
      <form ref={formRef} className="grid gap-3" onSubmit={charge}>
        <label className="field-label">Cliente<select className="field" value={customerId} onChange={(event) => changeCustomer(event.target.value)}>
          <option value="">Consumidor final</option>
          {customers.filter((item) => item.name !== "Consumidor final").map((item) => <option key={item.id} value={item.id}>{item.name}{item.price_list === "wholesale" ? " · mayor" : ""}</option>)}</select></label>
        <label className="field-label">Vendedor<select className="field" value={salesperson} disabled={pendingSeller !== null} onChange={(event) => { setSalesperson(event.target.value); localStorage.setItem(keys.seller, event.target.value); }}>
          {pendingSeller && !salespeople.includes(pendingSeller) && <option value={pendingSeller}>{pendingSeller}</option>}
          <option value="">Sin asignar</option>{salespeople.map((name) => <option key={name} value={name}>{name}</option>)}</select>
          {pendingSeller !== null && <small className="text-xs text-muted">Bloqueado hasta resolver el intento pendiente.</small>}</label>
        <div className="grid gap-1 rounded-xl bg-canvas p-3">
          <div className="flex justify-between text-sm"><span>Total con IVA</span><span>{money(total)}</span></div>
          {usd && <div className="flex justify-between text-sm"><span>IGTF 3 %</span><span>{money(igtf)}</span></div>}
          <div className="flex justify-between text-lg font-bold"><span>{provider ? "A cobrar hoy (inicial)" : "A cobrar"}</span><span>{money(provider ? downPayment : due)}</span></div>
          <div className="flex justify-between text-lg font-bold text-primary"><span>En Bs</span><span>{provider ? (rate ? `Bs ${number(downBs, 2)}` : "—") : dueBs != null ? `Bs ${number(dueBs, 2)}` : "—"}</span></div>
          <p className="text-xs text-muted">{rate ? `Tasa BCV ${number(rate, 4)} Bs/USD` : "No hay tasa BCV de hoy."}</p>
        </div>
        {providers.length > 0 && <fieldset className="grid gap-2"><legend className="field-label mb-1">Tipo de venta</legend>
          <div className="flex flex-wrap gap-2">
            <Button variant={!provider ? "default" : "outline"} aria-pressed={!provider} onClick={() => setProviderId("")}>De contado</Button>
            {providers.map((item) => <Button key={item.id} variant={providerId === item.id ? "default" : "outline"} aria-pressed={providerId === item.id}
              onClick={() => { setProviderId(item.id); setTerms(emptyTerms); }}>{item.name}</Button>)}</div></fieldset>}
        {provider ? <>
          <p className="rounded-xl bg-brand-soft p-3 text-sm">Crea la orden por <b>{money(total)}</b> en {provider.name} y copia aquí lo que aprobó.</p>
          <FinancingTermsFields idPrefix="caja" provider={provider} total={total} rate={rate} terms={terms} onChange={setTerms} />
          <p className="text-xs text-muted">{downPayment > 0 ? "Aquí solo cobras la inicial." : "No se cobra nada en caja."} Las cuotas se siguen en Ventas financiadas.</p>
        </> : null}
        {paying && <><fieldset className="grid gap-2"><legend className="field-label mb-1">{provider ? "Forma de pago de la inicial" : "Forma de pago"}</legend>
          <div className="flex flex-wrap gap-2">{methods.filter((item) => item !== "Otro").map((item) => <Button key={item} variant={method === item ? "default" : "outline"}
            aria-pressed={method === item} onClick={() => setMethod(item)}>{item}</Button>)}</div></fieldset>
        {bankMethods.has(method) && <label className="field-label">{method === "Zelle" ? "Cuenta Zelle que recibió" : "Banco donde entró el pago"}
          <input className="field" list="kortex-quick-banks" value={bank} onChange={(event) => setBank(event.target.value)} required />
          <datalist id="kortex-quick-banks">{(accounts.some((item) => item.kind === "bank" && item.currency === (usd ? "USD" : "VES"))
            ? accounts.filter((item) => item.kind === "bank" && item.currency === (usd ? "USD" : "VES")).map((item) => item.name)
            : method === "Zelle" ? banksUs : banksVe).map((item) => <option key={item} value={item} />)}</datalist></label>}
        {cash && <div className="grid gap-3 sm:grid-cols-2">
          <label className="field-label">Recibido {usd ? "USD" : "Bs"}<input className="field text-right" type="number" min="0" step="0.01" inputMode="decimal"
            value={received} onChange={(event) => setReceived(event.target.value)} placeholder={number(owed, 2)} /></label>
          <div className="field-label">Vuelto<p className={cn("field flex items-center justify-end font-bold", change != null && change < 0 && "text-crimson")} aria-live="polite">
            {change == null ? "—" : change < 0 ? `Faltan ${usd ? money(-change) : `Bs ${number(-change, 2)}`}` : usd ? money(change) : `Bs ${number(change, 2)}`}</p></div>
        </div>}
        {!cash && <label className="field-label">Referencia<input className="field" value={reference} maxLength={80} onChange={(event) => setReference(event.target.value)} /></label>}</>}
        {error && <p role="alert" className="notice-error">{error}</p>}
        {done && <p role="status" className="notice-ok">Venta {done.number} {done.financed_sale_id ? "financiada" : "cobrada"}: {money(done.total)} (Bs {number(done.total_bs, 2)}).{" "}
          <Link className="font-semibold underline" href={`/facturacion/entregas?doc=${done.id}`}>Ver o imprimir</Link></p>}
        <Button type="submit" disabled={busy || !items.length || !rate || !warehouseId || short.length > 0 || (change != null && change < 0) || Boolean(financing?.problem)}>
          {busy ? "Guardando…" : provider && !paying ? `Registrar venta con ${provider.name}`
            : `${provider ? "Cobrar inicial" : "Cobrar"} ${usd ? money(owed) : `Bs ${number(owed, 2)}`}${provider ? ` y registrar con ${provider.name}` : ""}`}</Button>
      </form>
    </Card>
  </main>;
}
