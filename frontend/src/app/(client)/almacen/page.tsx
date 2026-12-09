"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { KortexSpinner } from "@/components/ui/kortex-spinner";
import { SolarIcon } from "@/components/ui/solar-icon";
import { api, type DataRow } from "@/lib/api";
import { cn, money, number } from "@/lib/utils";

type Product = { id: string; sku: string; name: string; category: string; price: number; tax_rate: number; is_active: boolean; unit_cost?: number; stock: Record<string, number>; on_hand: number };
type Warehouse = { id: string; name: string };
type Tab = "productos" | "movimientos" | "importar";
const moveLabels: Record<string, string> = { import: "Carga por Excel", entry: "Entrada", adjustment: "Ajuste", dispatch: "Salida", return: "Devolución" };

export default function WarehousePage() {
  const [tab, setTab] = useState<Tab>("productos");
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
    <nav aria-label="Secciones del almacén" className="flex flex-wrap gap-2">
      {([["productos", "Productos y existencias"], ["movimientos", "Movimientos"], ["importar", "Cargar por Excel"]] as [Tab, string][]).map(([key, label]) =>
        <Button key={key} variant={tab === key ? "default" : "outline"} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</Button>)}
    </nav>
    {error && <div role="alert" className="notice-error flex flex-wrap items-center justify-between gap-3">{error}<Button variant="outline" onClick={reload}>Reintentar</Button></div>}
    {!products || !warehouses ? !error && <KortexSpinner label="Cargando productos…" />
      : tab === "movimientos" ? <Moves version={version} />
      : tab === "importar" ? <Import onDone={reload} />
      : <Products products={products} warehouses={warehouses} onSaved={reload} />}
  </main>;
}

function Products({ products, warehouses, onSaved }: { products: Product[]; warehouses: Warehouse[]; onSaved: () => void }) {
  const { can_view_margins } = useSession();
  const [editing, setEditing] = useState<Product | null>(null);
  const [panel, setPanel] = useState<"producto" | "ajuste" | "almacen">("producto");
  const [query, setQuery] = useState("");
  const [notice, setNotice] = useState<{ error: boolean; text: string }>();
  const [busy, setBusy] = useState(false);
  const visible = products.filter((item) => `${item.sku} ${item.name} ${item.category}`.toLowerCase().includes(query.toLowerCase()));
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
    const body = { sku: form.get("sku"), name: form.get("name"), category: form.get("category") || "Sin categoría", price: Number(form.get("price")),
      unit_cost: Number(form.get("unit_cost") ?? editing?.unit_cost ?? 0), tax_rate: Number(form.get("tax_rate")), is_active: form.has("is_active") };
    void send(editing ? `/almacen/productos/${editing.id}` : "/almacen/productos", editing ? "PUT" : "POST", body, "Producto guardado.");
  }
  function submitAdjustment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const cost = form.get("unit_cost");
    void send("/almacen/ajustes", "POST", { product_id: form.get("product_id"), warehouse_id: form.get("warehouse_id"), kind: form.get("kind"),
      quantity: Number(form.get("quantity")), unit_cost: cost ? Number(cost) : null, note: form.get("note") || null }, "Movimiento registrado.");
  }
  return <div className="grid gap-5 xl:grid-cols-[3fr_2fr]">
    <Card className="grid content-start gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2>Productos ({products.length})</h2>
        <input className="field max-w-64" aria-label="Buscar producto" placeholder="Buscar por SKU, nombre o categoría" value={query} onChange={(event) => setQuery(event.target.value)} /></div>
      {visible.length ? <div className="overflow-x-auto"><table className="data-table">
        <thead><tr><th>SKU</th><th>Producto</th><th className="text-right">Precio</th>{can_view_margins && <th className="text-right">Costo prom.</th>}<th className="text-right">IVA</th>
          {warehouses.map((item) => <th key={item.id} className="text-right">{item.name}</th>)}<th className="text-right">Total</th></tr></thead>
        <tbody>{visible.map((item) => <tr key={item.id} className={cn(editing?.id === item.id && "bg-brand-soft", !item.is_active && "opacity-60")}>
          <td className="whitespace-nowrap font-mono text-xs">{item.sku}</td>
          <td><button type="button" className="text-left font-semibold text-primary hover:underline" onClick={() => { setEditing(item); setPanel("producto"); setNotice(undefined); }}>{item.name}</button>
            <small className="block text-muted">{item.category}</small></td>
          <td className="text-right">{money(item.price)}</td>{can_view_margins && <td className="text-right">{money(item.unit_cost)}</td>}
          <td className="text-right">{number(item.tax_rate)}%</td>
          {warehouses.map((store) => <td key={store.id} className="text-right">{number(item.stock[store.name] ?? 0, (item.stock[store.name] ?? 0) % 1 ? 2 : 0)}</td>)}
          <td className={cn("text-right font-semibold", item.on_hand <= 0 && "text-crimson")}>{number(item.on_hand, item.on_hand % 1 ? 2 : 0)}</td>
        </tr>)}</tbody></table></div> : <p className="empty">{products.length ? "Ningún producto coincide." : "Crea productos o cárgalos por Excel."}</p>}
    </Card>
    <Card className="grid content-start gap-3">
      <div className="flex flex-wrap gap-2">
        {([["producto", editing ? "Editar producto" : "Nuevo producto"], ["ajuste", "Entrada o ajuste"], ["almacen", "Nuevo almacén"]] as const).map(([key, label]) =>
          <Button key={key} variant={panel === key ? "default" : "outline"} aria-pressed={panel === key} onClick={() => { setPanel(key); setNotice(undefined); }}>{label}</Button>)}
      </div>
      {panel === "producto" ? <form key={editing?.id ?? "new"} className="grid gap-3" onSubmit={submitProduct}>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="field-label">SKU<input className="field" name="sku" required maxLength={80} defaultValue={editing?.sku} /></label>
          <label className="field-label">Categoría<input className="field" name="category" maxLength={120} defaultValue={editing?.category} /></label>
        </div>
        <label className="field-label">Nombre<input className="field" name="name" required maxLength={200} defaultValue={editing?.name} /></label>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="field-label">Precio USD<input className="field" type="number" name="price" min="0" step="0.01" required defaultValue={editing?.price ?? ""} /></label>
          {can_view_margins && <label className="field-label">Costo USD<input className="field" type="number" name="unit_cost" min="0" step="0.0001" required defaultValue={editing?.unit_cost ?? ""} /></label>}
          <label className="field-label">IVA %<select className="field" name="tax_rate" defaultValue={editing?.tax_rate ?? 16}>{[16, 8, 0].map((value) => <option key={value} value={value}>{value}</option>)}</select></label>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-5" name="is_active" defaultChecked={editing?.is_active ?? true} /> Activo para la venta</label>
        <p className="text-xs text-muted">La existencia no se edita aquí: usa «Entrada o ajuste» o la carga por Excel, para que quede el movimiento.</p>
        {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
        <div className="flex justify-end gap-2">{editing && <Button variant="outline" onClick={() => setEditing(null)}>Cancelar</Button>}
          <Button type="submit" disabled={busy}>Guardar producto</Button></div>
      </form>
      : panel === "ajuste" ? <form className="grid gap-3" onSubmit={submitAdjustment}>
        <label className="field-label">Producto<select className="field" name="product_id" required defaultValue={editing?.id}>
          {products.map((item) => <option key={item.id} value={item.id}>{item.sku} · {item.name}</option>)}</select></label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="field-label">Almacén<select className="field" name="warehouse_id" required>{warehouses.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          <label className="field-label">Tipo<select className="field" name="kind"><option value="entry">Entrada (compra)</option><option value="adjustment">Ajuste (+ o −)</option></select></label>
          <label className="field-label">Cantidad<input className="field" type="number" name="quantity" step="any" required placeholder="Ej.: 10 o -2" /></label>
          {can_view_margins && <label className="field-label">Costo unitario USD (entradas)<input className="field" type="number" name="unit_cost" min="0" step="0.0001" /></label>}
        </div>
        <label className="field-label">Nota (opcional)<input className="field" name="note" maxLength={240} placeholder="Factura del proveedor, conteo físico…" /></label>
        <p className="text-xs text-muted">Las entradas recalculan el costo promedio del producto.</p>
        {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
        <Button type="submit" className="justify-self-end" disabled={busy || !products.length || !warehouses.length}>Registrar movimiento</Button>
      </form>
      : <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); void send("/almacen/almacenes", "POST", { name: new FormData(event.currentTarget).get("name") }, "Almacén creado."); }}>
        <label className="field-label">Nombre del almacén<input className="field" name="name" required maxLength={120} placeholder="Principal, Tienda Este…" /></label>
        <p className="text-xs text-muted">Almacenes actuales: {warehouses.map((item) => item.name).join(", ") || "ninguno"}.</p>
        {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
        <Button type="submit" className="justify-self-end" disabled={busy}>Crear almacén</Button>
      </form>}
    </Card>
  </div>;
}

function Moves({ version }: { version: number }) {
  const [rows, setRows] = useState<DataRow[]>();
  useEffect(() => {
    const controller = new AbortController();
    api<DataRow[]>("/almacen/movimientos", { signal: controller.signal })
      .then((items) => setRows(items.map((row) => ({ ...row, kind: moveLabels[String(row.kind)] ?? row.kind, date: String(row.date).slice(0, 10) }))))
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
      const result = await api<{ products: number; created: number; updated: number }>("/almacen/importar", {
        method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } });
      setNotice({ error: false, text: `Listo: ${result.products} productos (${result.created} nuevos y ${result.updated} actualizados).` });
      onDone();
    } catch (reason) { setNotice({ error: true, text: (reason as Error).message }); } finally { setBusy(false); }
  }
  return <Card className="grid max-w-2xl gap-4">
    <h2>Cargar inventario por Excel</h2>
    <ol className="grid list-decimal gap-1 pl-5 text-sm text-muted">
      <li>Descarga la plantilla y llena la hoja «Inventario»: SKU, Producto, Categoría, Costo, Precio, Existencia y Almacén.</li>
      <li>Si un producto está en varios almacenes, usa una fila por almacén.</li>
      <li>Al subirlo, la existencia de cada almacén queda igual a la del archivo y se registra el movimiento.</li>
    </ol>
    <div className="flex flex-wrap gap-3">
      <a className="inline-flex items-center gap-2 rounded-xl border border-line px-4 py-2 text-sm font-semibold" href="/api/almacen/plantilla" download>
        <SolarIcon name="download" /> Descargar plantilla</a>
      <label className={cn("inline-flex cursor-pointer items-center gap-2 rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-white", busy && "opacity-60")}>
        <SolarIcon name="archive" />{busy ? "Cargando…" : "Subir Excel"}
        <input type="file" accept=".xlsx" className="sr-only" disabled={busy}
          onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) void upload(file); }} />
      </label>
    </div>
    {notice && <p role={notice.error ? "alert" : "status"} className={notice.error ? "notice-error" : "notice-ok"}>{notice.text}</p>}
  </Card>;
}
