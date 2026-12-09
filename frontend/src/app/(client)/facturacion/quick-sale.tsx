"use client";

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { api } from "@/lib/api";
import { cn, money, number } from "@/lib/utils";
import { bankMethods, banksUs, banksVe, methods } from "../cobranzas/receivables";
import { priceFor, type Customer, type Product } from "./billing";

type Named = { id: string; name: string; channel: "wholesale" | "retail" };
type Item = { product: Product; quantity: number; unit_price: number; manual?: boolean };  // manual: precio cambiado a mano
type Done = { id: string; number: string; total: number; total_bs: number };

const usdMethods = new Set(["Efectivo USD", "Zelle"]);
const METHOD_KEY = "kortex-caja-metodo";  // la caja recuerda la última forma de pago usada en este equipo

// Caja al detal: buscar o escanear, cobrar y listo. Crea la nota de entrega confirmada, descuenta inventario y registra el cobro.
export function QuickSale() {
  const [products, setProducts] = useState<Product[]>();
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [warehouses, setWarehouses] = useState<Named[]>([]);
  const [rate, setRate] = useState<number | null>(null);
  const [warehouseId, setWarehouseId] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<Item[]>([]);
  const [method, setMethodState] = useState("Efectivo USD");
  const setMethod = (value: string) => { setMethodState(value); window.localStorage.setItem(METHOD_KEY, value); };
  const [notice, setNotice] = useState("");  // avisos del buscador, junto al campo
  const formRef = useRef<HTMLFormElement>(null);
  const [bank, setBank] = useState("");
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<Done>();
  const [active, setActive] = useState(0);
  const [received, setReceived] = useState("");
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const saved = window.localStorage.getItem(METHOD_KEY);
    if (saved && methods.includes(saved)) setMethodState(saved);
    // Ctrl+Enter cobra desde cualquier campo de la caja.
    const onKey = (event: KeyboardEvent) => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); formRef.current?.requestSubmit(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    Promise.all([api<Product[]>("/almacen/productos", { signal }), api<Customer[]>("/facturacion/clientes", { signal }),
      api<Named[]>("/almacen/almacenes", { signal }), api<{ bcv: number | null }>("/facturacion/tasa", { signal })])
      .then(([productList, customerList, warehouseList, today]) => {
        setProducts(productList.filter((item) => item.is_active !== false)); setCustomers(customerList); // La caja vende del inventario al detal; si aún no hay almacén al detal, deja elegir cualquiera.
        const retail = warehouseList.filter((item) => item.channel === "retail");
        setWarehouses(retail.length ? retail : warehouseList);
        setWarehouseId((retail[0] ?? warehouseList[0])?.id ?? ""); setRate(today.bcv);
      })
      .catch((reason: Error) => { if (!signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, []);
  const customer = customers.find((item) => item.id === customerId);
  const warehouseName = warehouses.find((item) => item.id === warehouseId)?.name ?? "";
  const matches = useMemo(() => {
    const text = query.trim().toLowerCase();
    if (!text || !products) return [];
    return products.filter((item) => item.sku.toLowerCase().includes(text) || item.name.toLowerCase().includes(text)).slice(0, 8);
  }, [query, products]);
  const total = items.reduce((sum, item) => sum + item.quantity * item.unit_price * (1 + item.product.tax_rate / 100), 0);
  const usd = usdMethods.has(method);
  const igtf = usd ? total * 0.03 : 0;
  const due = Math.round((total + igtf) * 100) / 100; // igual que el servidor: USD a centavos y luego a Bs
  const dueBs = rate ? Math.round(due * rate * 100) / 100 : null;
  const available = (product: Product) => Number(product.stock[warehouseName] ?? 0);
  const short = items.filter((item) => item.quantity > available(item.product));
  const cash = method.startsWith("Efectivo");
  const owed = usd ? due : dueBs ?? 0;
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
  async function charge(event: FormEvent) {
    event.preventDefault();
    if (!items.length) { setError("Agrega al menos un producto."); return; }
    if (bankMethods.has(method) && !bank.trim()) { setError("Indica el banco donde entró el pago."); return; }
    setBusy(true); setError("");
    try {
      const result = await api<Done>("/facturacion/venta-rapida", { method: "POST", body: JSON.stringify({
        customer_id: customerId || null, warehouse_id: warehouseId, currency: usd ? "USD" : "VES", method,
        bank: bankMethods.has(method) ? bank.trim() : null, reference: reference.trim() || null,
        lines: items.map((item) => ({ product_id: item.product.id, quantity: item.quantity, unit_price: item.unit_price })) }) });
      setDone(result); setItems([]); setReference(""); setCustomerId(""); setReceived("");
      setProducts(await api<Product[]>("/almacen/productos"));
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); search.current?.focus(); }
  }

  if (!products) return <main className="workspace">{error ? <p role="alert" className="notice-error">{error}</p> : <KortexSpinner label="Abriendo caja…" />}</main>;
  return <main className="workspace grid gap-5 xl:grid-cols-[3fr_2fr]">
    <Card className="grid content-start gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2>Venta rápida</h2>
        <label className="field-label">Almacén<select className="field" value={warehouseId} onChange={(event) => setWarehouseId(event.target.value)}>
          {warehouses.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      </div>
      <div className="relative">
        <label className="field-label">Producto o código<input ref={search} autoFocus className="field" value={query} placeholder="Escanea o escribe SKU o nombre y pulsa Enter"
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
        <p id="quick-sale-notice" role={notice ? "alert" : undefined} className={cn("mt-1 text-xs", notice ? "font-semibold text-crimson" : "text-muted")}>
          {notice || "↑ ↓ para elegir · Enter para agregar · Esc para limpiar · Ctrl+Enter para cobrar"}</p>
      </div>
      {items.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>Producto</th><th className="text-right">Cant.</th><th className="text-right">Precio</th><th className="text-right">Con IVA</th><th><span className="sr-only">Quitar</span></th></tr></thead>
        <tbody>{items.map((item, index) => <tr key={item.product.id}>
          <td><b>{item.product.sku}</b> · {item.product.name}
            {item.quantity > available(item.product) && <small className="block font-semibold text-crimson">Solo hay {number(available(item.product))} en {warehouseName}</small>}</td>
          <td className="text-right"><input className="field w-20 text-right" type="number" min="0.01" max={available(item.product)} step="any" aria-label={`Cantidad de ${item.product.name}`} value={item.quantity}
            onChange={(event) => setItems(items.map((row, at) => at === index ? { ...row, quantity: Number(event.target.value) } : row))} /></td>
          <td className="text-right"><input className="field w-24 text-right" type="number" min="0" step="0.01" aria-label={`Precio de ${item.product.name}`} value={item.manual ? item.unit_price : item.unit_price.toFixed(2)}
            onChange={(event) => setItems(items.map((row, at) => at === index ? { ...row, unit_price: Number(event.target.value), manual: true } : row))} /></td>
          <td className="text-right whitespace-nowrap">{money(item.quantity * item.unit_price * (1 + item.product.tax_rate / 100))}</td>
          <td><Button variant="ghost" aria-label={`Quitar ${item.product.name}`} onClick={() => setItems(items.filter((_, at) => at !== index))}>✕</Button></td>
        </tr>)}</tbody></table></div> : <p className="empty">Escanea o busca un producto para empezar.</p>}
    </Card>
    <Card className="grid content-start gap-3">
      <form ref={formRef} className="grid gap-3" onSubmit={charge}>
        <label className="field-label">Cliente<select className="field" value={customerId} onChange={(event) => changeCustomer(event.target.value)}>
          <option value="">Consumidor final</option>
          {customers.filter((item) => item.name !== "Consumidor final").map((item) => <option key={item.id} value={item.id}>{item.name}{item.price_list === "wholesale" ? " · mayor" : ""}</option>)}</select></label>
        <div className="grid gap-1 rounded-xl bg-canvas p-3">
          <div className="flex justify-between text-sm"><span>Total con IVA</span><span>{money(total)}</span></div>
          {usd && <div className="flex justify-between text-sm"><span>IGTF 3 %</span><span>{money(igtf)}</span></div>}
          <div className="flex justify-between text-lg font-bold"><span>A cobrar</span><span>{money(due)}</span></div>
          <div className="flex justify-between text-lg font-bold text-primary"><span>En Bs</span><span>{dueBs != null ? `Bs ${number(dueBs, 2)}` : "—"}</span></div>
          <p className="text-xs text-muted">{rate ? `Tasa BCV ${number(rate, 4)} Bs/USD` : "No hay tasa BCV de hoy."}</p>
        </div>
        <fieldset className="grid gap-2"><legend className="field-label mb-1">Forma de pago</legend>
          <div className="flex flex-wrap gap-2">{methods.filter((item) => item !== "Otro").map((item) => <Button key={item} variant={method === item ? "default" : "outline"}
            aria-pressed={method === item} onClick={() => setMethod(item)}>{item}</Button>)}</div></fieldset>
        {bankMethods.has(method) && <label className="field-label">{method === "Zelle" ? "Cuenta Zelle que recibió" : "Banco donde entró el pago"}
          <input className="field" list="kortex-quick-banks" value={bank} onChange={(event) => setBank(event.target.value)} required />
          <datalist id="kortex-quick-banks">{(method === "Zelle" ? banksUs : banksVe).map((item) => <option key={item} value={item} />)}</datalist></label>}
        {cash && <div className="grid gap-3 sm:grid-cols-2">
          <label className="field-label">Recibido {usd ? "USD" : "Bs"}<input className="field text-right" type="number" min="0" step="0.01" inputMode="decimal"
            value={received} onChange={(event) => setReceived(event.target.value)} placeholder={number(owed, 2)} /></label>
          <div className="field-label">Vuelto<p className={cn("field flex items-center justify-end font-bold", change != null && change < 0 && "text-crimson")} aria-live="polite">
            {change == null ? "—" : change < 0 ? `Faltan ${usd ? money(-change) : `Bs ${number(-change, 2)}`}` : usd ? money(change) : `Bs ${number(change, 2)}`}</p></div>
        </div>}
        {!cash && <label className="field-label">Referencia<input className="field" value={reference} maxLength={80} onChange={(event) => setReference(event.target.value)} /></label>}
        {error && <p role="alert" className="notice-error">{error}</p>}
        {done && <p role="status" className="notice-ok">Venta {done.number} cobrada: {money(done.total)} (Bs {number(done.total_bs, 2)}).{" "}
          <Link className="font-semibold underline" href={`/facturacion/entregas?doc=${done.id}`}>Ver o imprimir</Link></p>}
        <Button type="submit" disabled={busy || !items.length || !rate || !warehouseId || short.length > 0 || (change != null && change < 0)}>
          {busy ? "Cobrando…" : usd ? `Cobrar ${money(due)}` : `Cobrar Bs ${number(dueBs ?? 0, 2)}`}</Button>
      </form>
    </Card>
  </main>;
}
