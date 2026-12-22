"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { SolarIcon } from "@/components/ui/solar-icon";
import { api, type DataRow } from "@/lib/api";
import { cn, money, number } from "@/lib/utils";

type Product = { id: string; sku: string; name: string; category: string; price: number; wholesale_price: number | null; tax_rate: number; is_active: boolean; unit_cost?: number; can_edit_cost: boolean; stock: Record<string, number>; on_hand: number; min_stock: number | null };
const low = (item: Product) => item.min_stock != null && Number(item.on_hand) <= Number(item.min_stock);
type Warehouse = { id: string; name: string; channel: "wholesale" | "retail" };
const channelLabel = { wholesale: "Mayor", retail: "Detal" } as const;
export type Tab = "productos" | "movimientos" | "importar";
const moveLabels: Record<string, string> = { import: "Carga por Excel", entry: "Ingreso", exit: "Egreso", adjustment: "Ajuste por conteo", dispatch: "Salida", purchase: "Compra a proveedor", return: "Devolución", transfer: "Traslado" };

export function WarehousePage({ tab }: { tab: Tab }) {
  const [products, setProducts] = useState<Product[]>();
  const [warehouses, setWarehouses] = useState<Warehouse[]>();
  const [version, setVersion] = useState(0);
  const [error, setError] = useState("");
  const reload = () => setVersion((value) => value + 1);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([api<Product[]>("/almacen/productos", { signal: controller.signal }), api<Warehouse[]>("/almacen/almacenes", { signal: controller.signal })])
      .then(([items, stores]) => { setProducts(items); setWarehouses(stores); setError(""); })
      .catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [version]);
  return <main className="workspace grid gap-5">
    {error && <div role="alert" className="notice-error flex flex-wrap items-center justify-between gap-3">{error}<Button variant="outline" onClick={reload}>Reintentar</Button></div>}
    {!products || !warehouses ? !error && <KortexSpinner label="Cargando productos…" />
      : tab === "movimientos" ? <Moves version={version} />
      : tab === "importar" ? <Import onDone={reload} />
      : <Products products={products} warehouses={warehouses} onSaved={reload} />}
  </main>;
}

function Products({ products, warehouses, onSaved }: { products: Product[]; warehouses: Warehouse[]; onSaved: () => void }) {
  const { can_view_margins, tenant } = useSession();
  const dual = tenant?.has_dual_sales_channels;
  const atLimit = tenant?.warehouse_limit != null && warehouses.length >= tenant.warehouse_limit;
  const [editing, setEditing] = useState<Product | null>(null);
  const [panel, setPanel] = useState<"producto" | "ajuste" | "traslado" | "almacen" | null>(products.length ? null : "producto");
  const [kind, setKind] = useState("entry");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"all" | "low" | "empty" | "inactive">("all");
  const [notice, setNotice] = useState<{ error: boolean; text: string }>();
  const [busy, setBusy] = useState(false);
  const lowCount = products.filter((item) => item.is_active && low(item)).length;
  const visible = products.filter((item) => `${item.sku} ${item.name} ${item.category}`.toLowerCase().includes(query.toLowerCase())
    && (filter === "all" ? true : filter === "low" ? item.is_active && low(item) : filter === "empty" ? item.is_active && Number(item.on_hand) <= 0 : !item.is_active));
  async function send(path: string, method: string, body: object, done: string) {
    setBusy(true);
    try {
      await api(path, { method, body: JSON.stringify(body) });
      setNotice({ error: false, text: done }); setEditing(null); onSaved();
    } catch (reason) { setNotice({ error: true, text: (reason as Error).message }); } finally { setBusy(false); }
  }
  function submitProduct(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body: Record<string, unknown> = { sku: form.get("sku"), name: form.get("name"), category: form.get("category") || "Sin categoría", price: Number(form.get("price")), wholesale_price: form.get("wholesale_price") ? Number(form.get("wholesale_price")) : null,
      tax_rate: Number(form.get("tax_rate")), is_active: form.has("is_active"),
      min_stock: form.get("min_stock") ? Number(form.get("min_stock")) : null };
    if (!editing) body.unit_cost = Number(form.get("unit_cost") ?? 0);
    else if (editing.can_edit_cost) {
      const nextCost = Number(form.get("unit_cost"));
      if (Math.abs(nextCost - Number(editing.unit_cost ?? 0)) > 0.00001) {
        body.unit_cost = nextCost;
        body.base_unit_cost = Number(editing.unit_cost ?? 0);
      }
    }
    void send(editing ? `/almacen/productos/${editing.id}` : "/almacen/productos", editing ? "PUT" : "POST", body, "Producto guardado.");
  }
  function submitAdjustment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const cost = form.get("unit_cost");
    void send("/almacen/ajustes", "POST", { product_id: form.get("product_id"), warehouse_id: form.get("warehouse_id"), kind: form.get("kind"),
      quantity: Number(form.get("quantity")), unit_cost: cost ? Number(cost) : null, note: form.get("note") || null }, "Movimiento registrado.");
  }
  function submitTransfer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void send("/almacen/traslados", "POST", { product_id: form.get("product_id"), from_warehouse_id: form.get("from"), to_warehouse_id: form.get("to"),
      quantity: Number(form.get("quantity")), note: form.get("note") || null }, "Traslado registrado.");
  }
  const byChannel = (channel: Warehouse["channel"]) => warehouses.filter((item) => item.channel === channel);
  const totals = dual && warehouses.length > 2;  // con un almacén por canal repetirían la existencia
  const sumOf = (item: Product, channel: Warehouse["channel"]) => byChannel(channel).reduce((sum, store) => sum + Number(item.stock[store.name] ?? 0), 0);
  return <div className={cn("grid gap-5", panel && "xl:grid-cols-[3fr_2fr]")}>
    <div className="flex flex-wrap gap-2 xl:col-span-full">
      {([["producto", editing ? "Editar producto" : "Nuevo producto"], ["ajuste", "Ingreso o egreso"], ["traslado", "Traslado"], ["almacen", "Almacenes"]] as const).map(([key, label]) =>
        <Button key={key} variant={panel === key ? "default" : "outline"} aria-pressed={panel === key} onClick={() => { setPanel(key); setNotice(undefined); }}>{label}</Button>)}
    </div>
    <Card className="grid content-start gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2>Productos ({products.length})</h2>
        <div className="flex flex-wrap gap-2">
          <input className="field max-w-64" aria-label="Buscar producto" placeholder="Buscar por SKU, nombre o categoría" value={query} onChange={(event) => setQuery(event.target.value)} />
          <select className="field w-auto" aria-label="Filtrar productos" value={filter} onChange={(event) => setFilter(event.target.value as typeof filter)}>
            <option value="all">Todos</option><option value="low">Por reponer</option><option value="empty">Sin existencia</option><option value="inactive">Inactivos</option></select></div></div>
      {lowCount > 0 && filter !== "low" && <button type="button" className="notice-error text-left" onClick={() => setFilter("low")}>
        {lowCount === 1 ? "1 producto está" : `${lowCount} productos están`} en su existencia mínima o por debajo. Ver cuáles reponer.</button>}
      {visible.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>SKU</th><th>Producto</th><th className="text-right">{dual ? "Detal" : "Precio"}</th>{dual && <th className="text-right">Mayor</th>}{can_view_margins && <th className="text-right">Costo prom.</th>}<th className="text-right">IVA</th>
          {warehouses.map((item) => <th key={item.id} className="text-right">{item.name}{dual && <span className="block text-xs font-normal text-muted">{channelLabel[item.channel]}</span>}</th>)}
          {totals && <><th className="text-right">Total mayor</th><th className="text-right">Total detal</th></>}</tr></thead>
        <tbody>{visible.map((item) => <tr key={item.id} className={cn(editing?.id === item.id && "bg-brand-soft", !item.is_active && "opacity-60")}>
          <td className="whitespace-nowrap font-mono text-xs">{item.sku}</td>
          <td><button type="button" className="text-left font-semibold text-primary hover:underline" onClick={() => { setEditing(item); setPanel("producto"); setNotice(undefined); }}>{item.name}</button>
            <small className="block text-muted">{item.category}{low(item) && item.is_active && <span className="font-semibold text-crimson"> · reponer (mín. {number(item.min_stock)})</span>}</small></td>
          <td className="text-right">{money(item.price)}</td>{dual && <td className="text-right">{item.wholesale_price != null ? money(item.wholesale_price) : "—"}</td>}{can_view_margins && <td className="text-right">{money(item.unit_cost)}</td>}
          <td className="text-right">{number(item.tax_rate)}%</td>
          {warehouses.map((store) => <td key={store.id} className="text-right">{number(item.stock[store.name] ?? 0, (item.stock[store.name] ?? 0) % 1 ? 2 : 0)}</td>)}
          {totals && (["wholesale", "retail"] as const).map((channel) => <td key={channel} className={cn("text-right font-semibold", sumOf(item, channel) <= 0 && "text-crimson")}>
            {number(sumOf(item, channel), sumOf(item, channel) % 1 ? 2 : 0)}</td>)}
        </tr>)}</tbody></table></div> : <p className="empty">{products.length ? "Ningún producto coincide." : "Crea productos o cárgalos por Excel."}</p>}
    </Card>
    {panel && <Card className="grid content-start gap-3">
      <Button variant="ghost" className="justify-self-end" onClick={() => { setPanel(null); setEditing(null); setNotice(undefined); }}>Cerrar</Button>
      {panel === "producto" ? <form key={editing?.id ?? "new"} className="grid gap-3" onSubmit={submitProduct}>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="field-label">SKU<input className="field" name="sku" required maxLength={80} defaultValue={editing?.sku} /></label>
          <label className="field-label">Categoría<input className="field" name="category" maxLength={120} defaultValue={editing?.category} /></label>
        </div>
        <label className="field-label">Nombre<input className="field" name="name" required maxLength={200} defaultValue={editing?.name} /></label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="field-label">{dual ? "Precio detal USD" : "Precio USD"}<input className="field" type="number" name="price" min="0" step="0.01" required defaultValue={editing?.price ?? ""} /></label>
          {dual && <label className="field-label">Precio mayor USD<input className="field" type="number" name="wholesale_price" min="0" step="0.01" placeholder="Igual al detal" defaultValue={editing?.wholesale_price ?? ""} /></label>}
          {can_view_margins && <label className="field-label">Costo USD<input className="field" type="number" name="unit_cost" min="0" step="0.0001" required defaultValue={editing?.unit_cost ?? ""}
            disabled={editing ? !editing.can_edit_cost : products[0]?.can_edit_cost === false} />
            {editing && !editing.can_edit_cost && <small className="text-xs text-muted">En FIFO/LIFO el costo lo calculan las compras.</small>}</label>}
          <label className="field-label">IVA %<select className="field" name="tax_rate" defaultValue={editing?.tax_rate ?? 16}>{[16, 8, 0].map((value) => <option key={value} value={value}>{value}</option>)}</select></label>
          <label className="field-label">Existencia mínima<input className="field" type="number" name="min_stock" min="0" step="any" placeholder="Sin aviso" defaultValue={editing?.min_stock ?? ""} /></label>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-5" name="is_active" defaultChecked={editing?.is_active ?? true} /> Activo para la venta</label>
        <p className="text-xs text-muted">La existencia no se edita aquí: usa «Ingreso o egreso» o la carga por Excel, para que quede el movimiento.</p>
        {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
        <div className="flex justify-end gap-2">{editing && <Button variant="outline" onClick={() => setEditing(null)}>Cancelar</Button>}
          <Button type="submit" disabled={busy}>Guardar producto</Button></div>
      </form>
      : panel === "ajuste" ? <form className="grid gap-3" onSubmit={submitAdjustment}>
        <p className="rounded-xl bg-brand-soft p-3 text-sm">¿Compraste mercancía a un proveedor? Regístrala en <Link className="font-semibold text-primary underline" href="/compras/documentos?nuevo=1">Compras</Link> para que suba el inventario y quede la cuenta por pagar.</p>
        <label className="field-label">Producto<select className="field" name="product_id" required defaultValue={editing?.id}>
          {products.map((item) => <option key={item.id} value={item.id}>{item.sku} · {item.name}</option>)}</select></label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="field-label">Almacén<select className="field" name="warehouse_id" required>{warehouses.map((item) => <option key={item.id} value={item.id}>{item.name}{dual && ` · ${channelLabel[item.channel]}`}</option>)}</select></label>
          <label className="field-label">Tipo<select className="field" name="kind" value={kind} onChange={(event) => setKind(event.target.value)}>
            <option value="entry">Ingreso manual (devolución de cliente o ajuste)</option><option value="exit">Egreso (consumo, merma, daño)</option>
            <option value="adjustment">Ajuste por conteo (+ o −)</option></select></label>
          <label className="field-label">Cantidad<input className="field" type="number" name="quantity" step="any" required min={kind === "adjustment" ? undefined : "0.0001"}
            placeholder={kind === "adjustment" ? "Ej.: 5 o -2" : "Ej.: 10"} /></label>
          {can_view_margins && kind === "entry" && <label className="field-label">Costo unitario USD<input className="field" type="number" name="unit_cost" min="0" step="0.0001" placeholder="Igual al promedio" /></label>}
        </div>
        <label className="field-label">Nota (opcional)<input className="field" name="note" maxLength={240} placeholder="Factura del proveedor, conteo físico…" /></label>
        <p className="text-xs text-muted">{kind === "entry" ? "El ingreso manual recalcula el costo (o crea una capa en FIFO/LIFO)." : kind === "exit" ? "El egreso descuenta la existencia al costo vigente." : "Usa el ajuste para cuadrar con el conteo físico: positivo suma, negativo resta."}</p>
        {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
        <Button type="submit" className="justify-self-end" disabled={busy || !products.length || !warehouses.length}>Registrar movimiento</Button>
      </form>
      : panel === "traslado" ? <form className="grid gap-3" onSubmit={submitTransfer}>
        <label className="field-label">Producto<select className="field" name="product_id" required defaultValue={editing?.id}>
          {products.map((item) => <option key={item.id} value={item.id}>{item.sku} · {item.name}</option>)}</select></label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="field-label">Desde<select className="field" name="from" required defaultValue={byChannel("wholesale")[0]?.id}>
            {warehouses.map((item) => <option key={item.id} value={item.id}>{item.name}{dual && ` · ${channelLabel[item.channel]}`}</option>)}</select></label>
          <label className="field-label">Hacia<select className="field" name="to" required defaultValue={byChannel("retail")[0]?.id}>
            {warehouses.map((item) => <option key={item.id} value={item.id}>{item.name}{dual && ` · ${channelLabel[item.channel]}`}</option>)}</select></label>
          <label className="field-label">Cantidad<input className="field" type="number" name="quantity" min="0.0001" step="any" required /></label>
          <label className="field-label">Nota (opcional)<input className="field" name="note" maxLength={240} placeholder="Reposición de tienda…" /></label>
        </div>
        <p className="text-xs text-muted">Pasa mercancía de un inventario a otro, por ejemplo del mayor al detal. No cambia el costo promedio.</p>
        {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
        <Button type="submit" className="justify-self-end" disabled={busy || warehouses.length < 2}>Registrar traslado</Button>
      </form>
      : <div className="grid gap-4">
        <ul className="grid gap-2">{warehouses.map((item) => <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-canvas px-3 py-2">
          <span className="font-semibold">{item.name}</span>
          {dual && <label className="flex items-center gap-2 text-sm">Inventario<select className="field" value={item.channel} disabled={busy}
            onChange={(event) => void send(`/almacen/almacenes/${item.id}`, "PUT", { name: item.name, channel: event.target.value }, `${item.name} ahora es inventario ${event.target.value === "retail" ? "al detal" : "al mayor"}.`)}>
            <option value="wholesale">Al mayor</option><option value="retail">Al detal</option></select></label>}</li>)}</ul>
        <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget);
          void send("/almacen/almacenes", "POST", { name: form.get("name"), channel: form.get("channel") ?? tenant?.single_channel }, "Almacén creado."); }}>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="field-label">Nuevo almacén<input className="field" name="name" required maxLength={120} placeholder="Principal, Tienda Este…" /></label>
            {dual && <label className="field-label">Inventario<select className="field" name="channel"><option value="wholesale">Al mayor</option><option value="retail">Al detal</option></select></label>}
          </div>
          {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
          <Button type="submit" className="justify-self-end" disabled={busy || atLimit}>Crear almacén</Button>
        </form>
        {atLimit && <p className="text-sm text-muted">Alcanzaste el límite de almacenes de tu plan.</p>}
        {dual && <p className="text-xs text-muted">La venta rápida descuenta del inventario al detal. Las notas de clientes al mayor salen por defecto del inventario al mayor.</p>}
      </div>}
    </Card>}
  </div>;
}

const caracasDay = new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Caracas" });

function Moves({ version }: { version: number }) {
  const [rows, setRows] = useState<DataRow[]>();
  useEffect(() => {
    const controller = new AbortController();
    api<DataRow[]>("/almacen/movimientos", { signal: controller.signal })
      .then((items) => setRows(items.map((row) => ({ ...row, kind: moveLabels[String(row.kind)] ?? row.kind, date: caracasDay.format(new Date(String(row.date))) }))))  // el día en Venezuela, no en UTC
      .catch(() => setRows([]));
    return () => controller.abort();
  }, [version]);
  return <Card className="grid gap-3"><h2>Últimos movimientos</h2>
    {!rows ? <KortexSpinner label="Cargando movimientos…" /> : <DataTable rows={rows} initialRows={25} columns={[
      { key: "date", label: "Fecha", display: "date" }, { key: "kind", label: "Tipo" }, { key: "sku", label: "SKU", display: "sku" },
      { key: "product", label: "Producto" }, { key: "warehouse", label: "Almacén" }, { key: "quantity", label: "Cantidad", display: "number" },
      { key: "note", label: "Referencia" }]} />}
  </Card>;
}

function Import({ onDone }: { onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ error: boolean; text: string }>();
  async function upload(file: File) {
    setBusy(true); setNotice(undefined);
    try {
      const result = await api<{ products: number; created: number; updated: number; stock_changes: number }>("/almacen/importar", {
        method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } });
      setNotice({ error: false, text: `Listo: ${result.products} productos (${result.created} nuevos y ${result.updated} actualizados), ${result.stock_changes} existencias ajustadas.` });
      onDone();
    } catch (reason) { setNotice({ error: true, text: (reason as Error).message }); } finally { setBusy(false); }
  }
  return <Card className="grid max-w-2xl gap-4">
    <h2>Cargar inventario o conteo físico por Excel</h2>
    <ol className="grid list-decimal gap-1 pl-5 text-sm text-muted">
      <li>Descarga el inventario actual (o la plantilla vacía, si aún no tienes productos).</li>
      <li>Corrige lo que haga falta: la existencia contada, precios, existencia mínima o productos nuevos. Si un producto está en varios almacenes, va una fila por almacén.</li>
      <li>Súbelo: la existencia de cada almacén queda igual a la del archivo y cada diferencia queda como movimiento.</li>
    </ol>
    <div className="flex flex-wrap gap-3">
      <a className="inline-flex items-center gap-2 rounded-xl border border-line px-4 py-2 text-sm font-semibold" href="/api/almacen/plantilla" download>
        <SolarIcon name="download" /> Descargar inventario actual</a>
      <label className={cn("inline-flex cursor-pointer items-center gap-2 rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-white", busy && "opacity-60")}>
        <SolarIcon name="archive" />{busy ? "Cargando…" : "Subir Excel"}
        <input type="file" accept=".xlsx" className="sr-only" disabled={busy}
          onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) void upload(file); }} />
      </label>
    </div>
    {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
  </Card>;
}
