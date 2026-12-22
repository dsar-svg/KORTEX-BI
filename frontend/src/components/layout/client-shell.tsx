"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Fragment, createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { SolarIcon, type SolarIconName } from "@/components/ui/solar-icon";
import { Button } from "@/components/ui/button";
import { useLogout, useSession } from "./session";
import { financedSalesPath, cashPlannerPath, channelLabels, commissionsPath, labels, purchasesPath, receivablesPath, routes, treasuryPath, type Module, type SalesChannel } from "@/lib/api";
import { businessDate, cn, localDate } from "@/lib/utils";
import { KortexLogo } from "./kortex-logo";
import { useGuidedTour } from "@/components/tour/guided-tour";

type Filters = { start: string; end: string; warehouse: string; channel: SalesChannel | ""; company: string };
const FilterContext = createContext<Filters>({ start: "", end: "", warehouse: "", channel: "", company: "" });
export const useFilters = () => useContext(FilterContext);
const icons = {
  pulso: "chart-square", ventas: "graph-up", clientes: "users-group-two-rounded", finanzas: "wallet",
  inventario: "archive", agente: "chat-round-dots", facturacion: "bill-list", almacen: "box", equipo: "users-group-rounded", suscripcion: "card", configuracion: "settings",
} satisfies Record<Module, SolarIconName>;
const financeLinks = [
  { href: routes.finanzas, label: "Cartera" },
  { href: cashPlannerPath, label: "Proyección de caja" },
];
const migrationPath = "/migracion";
type Space = "analisis" | "operacion";
type Entry = { href: string; label: string; icon: SolarIconName; module: Module; group?: string; sections?: { href: string; label: string }[] };
// Dos espacios para no mezclar reportes (datos del ERP) con el trabajo diario (documentos propios).
const analysisModules: Module[] = ["pulso", "ventas", "clientes", "finanzas", "inventario", "agente"];
const accountModules: Module[] = ["equipo", "suscripcion", "configuracion"];
const operationEntries: Entry[] = [
  { group: "Vender", href: "/facturacion/caja", label: "Ventas al detal", icon: "card", module: "facturacion", sections: [
    { href: "/facturacion/caja", label: "Venta rápida" }, { href: "/facturacion/detal", label: "Ventas realizadas" }] },
  { group: "Vender", href: routes.facturacion, label: "Ventas al mayor", icon: "bill-list", module: "facturacion", sections: [
    { href: routes.facturacion, label: "Cotizaciones" }, { href: "/facturacion/pedidos", label: "Pedidos" },
    { href: "/facturacion/salidas", label: "Notas de salida" }, { href: "/facturacion/entregas", label: "Notas de entrega" }] },
  { group: "Vender", href: "/facturacion/clientes", label: "Clientes", icon: "users-group-two-rounded", module: "facturacion" },
  { group: "Cobrar", href: receivablesPath, label: "Cuentas por cobrar", icon: "wallet-money", module: "facturacion", sections: [
    { href: receivablesPath, label: "Resumen" }, { href: `${receivablesPath}/notas`, label: "Notas por cobrar" },
    { href: `${receivablesPath}/cobros`, label: "Cobros" }, { href: `${receivablesPath}/estado`, label: "Estado de cuenta" }] },
  { group: "Cobrar", href: financedSalesPath, label: "Ventas financiadas", icon: "calendar", module: "finanzas", sections: [
    { href: financedSalesPath, label: "Ventas y margen" }, { href: `${financedSalesPath}/cuotas`, label: "Cuotas de financiadoras" },
    { href: `${financedSalesPath}/productos`, label: "Por producto" },
    { href: `${financedSalesPath}/financiadoras`, label: "Financiadoras" }, { href: `${financedSalesPath}/tasas`, label: "Tasas de cambio" }] },
  { group: "Inventario y compras", href: routes.almacen, label: labels.almacen, icon: "box", module: "almacen", sections: [
    { href: routes.almacen, label: "Productos y existencias" }, { href: "/almacen/movimientos", label: "Movimientos" },
    { href: "/almacen/importar", label: "Cargar por Excel" }] },
  { group: "Inventario y compras", href: purchasesPath, label: "Compras y proveedores", icon: "garage", module: "facturacion", sections: [
    { href: purchasesPath, label: "Resumen" }, { href: `${purchasesPath}/documentos`, label: "Compras" },
    { href: `${purchasesPath}/por-pagar`, label: "Por pagar" }, { href: `${purchasesPath}/pagos`, label: "Pagos" },
    { href: `${purchasesPath}/proveedores`, label: "Proveedores" }] },
  { group: "Dinero", href: treasuryPath, label: "Caja y bancos", icon: "buildings-2", module: "finanzas" },
  { group: "Dinero", href: commissionsPath, label: "Comisiones", icon: "stars", module: "facturacion", sections: [
    { href: commissionsPath, label: "Cálculo" }, { href: `${commissionsPath}/tabulador`, label: "Tabulador" }] },
  { group: "Puesta en marcha", href: migrationPath, label: "Migración inicial", icon: "database", module: "almacen" },
];

export function ClientShell({ children }: { children: ReactNode }) {
  const session = useSession();
  const logout = useLogout();
  const pathname = usePathname();
  const router = useRouter();
  const tour = useGuidedTour(pathname, session.id);
  const operation = operationEntries.find((entry) => entry.href === pathname || entry.sections?.some((section) => section.href === pathname));
  const financeHref = pathname;
  const financeSection = financeLinks.find(link => link.href === financeHref);
  const financeDetail = !!financeSection && pathname !== routes.finanzas;
  const module = operation?.module ?? (financeSection ? "finanzas" : (Object.keys(routes) as Module[]).find((item) => routes[item] === pathname) ?? "pulso");
  const lastPage = useRef<Partial<Record<Space, string>>>({});
  const [space, setSpace] = useState<Space>(operation ? "operacion" : "analisis");
  useEffect(() => {
    if (operation) lastPage.current.operacion = pathname;
    else if (analysisModules.includes(module)) lastPage.current.analisis = pathname;
    if (operation) setSpace("operacion");
    else if (analysisModules.includes(module)) setSpace("analisis");
  }, [operation, module, pathname]);
  const header = useRef<HTMLElement>(null);
  useEffect(() => {
    const element = header.current;
    if (!element) return;
    const resize = new ResizeObserver(() => {
      document.documentElement.style.setProperty("--portal-header-height", `${element.offsetHeight}px`);
    });
    resize.observe(element);
    return () => {
      resize.disconnect();
      document.documentElement.style.removeProperty("--portal-header-height");
    };
  }, []);
  const [drawer, setDrawer] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const today = businessDate();
  const firstOfMonth = `${today.slice(0, 7)}-01`;
  const [filters, setFilters] = useState<Filters>(() => ({ start: firstOfMonth, end: today, warehouse: "", channel: "", company: "" }));
  const [draft, setDraft] = useState({ start: filters.start, end: filters.end });
  const status = session.sync?.status;
  const lastSync = session.sync?.last_sync_at;
  const simulated = !!session.tenant?.is_demo;
  const syncLabel = simulated ? "Datos de demostración"
    : status === "syncing" ? (lastSync ? "Sincronizando datos" : "Sincronizando por primera vez")
    : status === "healthy" ? `${{ odoo_17: "Odoo 17", profit_plus: "Profit Plus", excel: "Excel" }[session.sync?.erp_type ?? "odoo_17"]} · Sincronizado`
      : status === "error" ? "Error de sincronización"
        : lastSync ? "Actualización pendiente" : "Sin sincronización";
  const lockedCustomers = session.tenant?.plan_tier === "pulso";
  const visibleFilters = !operation && !financeDetail && !accountModules.includes(module) && !(module === "clientes" && lockedCustomers);
  const hasDualChannels = session.tenant?.has_dual_sales_channels === true;
  const mixedReports = !!session.operation_warehouses && ["ventas", "pulso", "clientes", "inventario", "finanzas", "agente"].includes(module);
  const native = mixedReports && filters.company === "operations";
  const company = session.companies.find(({ id }) => String(id) === filters.company);
  const warehouses = native ? session.operation_warehouses! : company?.warehouses ?? session.warehouses;
  const activeFilters = { ...filters, company: native || company ? filters.company : "",
    warehouse: warehouses.includes(filters.warehouse) ? filters.warehouse : "", channel: hasDualChannels ? filters.channel : "" as const };
  const displayRole = { superadmin: "Soporte", owner_admin: "Dirección General", area_manager: "Gerencia de Área", sales_rep: "Ejecutivo Comercial" }[session.role];
  const financeTabs = financeLinks.filter(link =>
    link.href !== cashPlannerPath || (session.role === "owner_admin" && session.tenant?.plan_tier !== "pulso"));
  const moduleEntry = (item: Module): Entry => ({ href: routes[item], label: labels[item], icon: icons[item], module: item });
  const allowed = (item: Module) => session.modules.includes(item) || (item === "clientes" && lockedCustomers);
  const spaces: Record<Space, Entry[]> = {
    analisis: analysisModules.filter(allowed).map(moduleEntry),
    operacion: session.tenant?.product_type === "connected" ? [] : operationEntries.filter(entry => {
      if (!allowed(entry.module)) return false;
      if (entry.href === migrationPath && !allowed("facturacion")) return false;  // el servidor pide ambos módulos
      if (entry.href === commissionsPath && session.tenant?.plan_tier === "pulso") return false;
      if (entry.href === financedSalesPath && !session.tenant?.permits_financing) return false;
      return ![treasuryPath, financedSalesPath, purchasesPath, commissionsPath].includes(entry.href) || session.can_view_margins;
    }),
  };
  // Con un solo canal no hay «mayor»: el mismo flujo de cotización a entrega lleva un nombre neutro.
  const entryLabel = (entry: Entry) => entry.href === routes.facturacion && !hasDualChannels ? "Pedidos y entregas" : entry.label;
  const both = spaces.analisis.length > 0 && spaces.operacion.length > 0;
  const shown = both ? spaces[space] : [...spaces.analisis, ...spaces.operacion];
  function navLink(entry: Entry) {
    const active = entry.href === pathname || entry === operation || (entry.href === routes.finanzas && !!financeSection);
    return <div key={entry.href}><Link href={entry.href} onClick={() => setDrawer(false)} aria-current={pathname === entry.href ? "page" : undefined}
      className={cn("flex min-h-11 items-center gap-3 rounded-xl px-3 py-2 text-[13px] font-semibold transition-colors duration-120 lg:min-h-10", active && !financeDetail && !entry.sections ? "bg-white text-primary" : "hover:bg-white/60")}>
      <SolarIcon name={entry.icon} size={20} className={cn("size-5 shrink-0", active ? "text-primary" : "text-slate-500/85")} /> {entryLabel(entry)}
      {entry.module === "clientes" && lockedCustomers && <SolarIcon name="lock-keyhole" size={15} className="ml-auto text-slate-500" />}
    </Link>{entry.href === routes.finanzas && financeNavigation(true)}
      {active && entry.sections && <ul aria-label={`Secciones de ${entryLabel(entry)}`} className="ml-5 grid border-l border-sidebar/20 pl-2">
        {entry.sections.filter(section => !(entry.href === financedSalesPath && session.tenant?.plan_tier === "pulso" && [financedSalesPath, `${financedSalesPath}/productos`].includes(section.href))).map((section) => <li key={section.href}><Link href={section.href} onNavigate={() => setDrawer(false)}
          aria-current={section.href === pathname ? "page" : undefined}
          className={cn("flex min-h-9 items-center rounded-lg px-3 text-[13px] whitespace-nowrap hover:bg-white/70", section.href === pathname && "bg-white font-bold text-primary")}>
          {section.label}</Link></li>)}
      </ul>}</div>;
  }
  function financeNavigation(sidebar: boolean) {
    const links = financeTabs.filter(link => !sidebar || link.href !== routes.finanzas);
    if (financeTabs.length < 2) return null;
    return <ul aria-label="Vistas de Finanzas" className={sidebar
      ? "ml-5 grid border-l border-sidebar/20 pl-2"
      : "flex gap-1 overflow-x-auto px-4 pb-2 sm:px-6"}>
      {links.map(link => <li key={link.href} className="shrink-0">
        <Link href={link.href} aria-current={link.href === financeHref ? "page" : undefined}
          onNavigate={() => setDrawer(false)}
          className={cn("flex min-h-9 items-center rounded-lg px-3 text-[13px] whitespace-nowrap focus-visible:outline-2 focus-visible:outline-primary",
            sidebar ? "hover:bg-white/70" : "bg-canvas",
            link.href === financeHref && (sidebar ? "bg-white font-bold text-primary" : "bg-brand-soft font-bold text-primary"))}>
          {link.label}
        </Link>
      </li>)}
    </ul>;
  }
  return <div className="min-h-dvh lg:grid lg:grid-cols-[260px_minmax(0,1fr)]">
    {drawer && <button className="fixed inset-0 z-30 bg-ink/30 lg:hidden" aria-label="Cerrar navegación" onClick={() => setDrawer(false)} />}
    <aside id="client-sidebar" className={cn("fixed inset-y-0 left-0 z-40 flex w-[260px] flex-col justify-between overflow-y-auto border-r border-sidebar/10 bg-teal-soft text-sidebar lg:sticky lg:top-0 lg:h-dvh", !drawer && "max-lg:hidden")}>
      <div className="px-3.5 pt-4">
        <div className="flex items-center justify-between gap-2 px-2">
          <KortexLogo showDescriptor />
          <Button variant="ghost" className="px-2 text-sidebar hover:bg-white/70 hover:text-sidebar lg:hidden" aria-label="Cerrar menú" onClick={() => setDrawer(false)}><SolarIcon name="close-circle" /></Button>
        </div>
        {both && <div role="group" aria-label="Espacio de trabajo" className="mt-5 grid grid-cols-2 gap-1 rounded-xl bg-white/60 p-1">
          {([["analisis", "Análisis"], ["operacion", "Operación"]] as [Space, string][]).map(([key, label]) =>
            <button key={key} type="button" aria-pressed={space === key}
              className={cn("min-h-9 rounded-lg text-[13px] font-semibold", space === key ? "bg-white text-primary shadow-sm" : "text-sidebar/80 hover:bg-white/70")}
              onClick={() => { setSpace(key); if (!spaces[key].some((entry) => entry.href === pathname)) router.push(lastPage.current[key] ?? spaces[key][0].href); }}>{label}</button>)}
        </div>}
        <nav aria-label="Navegación principal" className="mt-4 grid gap-1">
          {shown.map((entry, index) => <Fragment key={entry.href}>
            {entry.group && entry.group !== shown[index - 1]?.group && <p className={cn("px-3 text-[11px] font-semibold uppercase tracking-wide text-sidebar/70", index > 0 && "mt-3")}>{entry.group}</p>}
            {navLink(entry)}</Fragment>)}
          {accountModules.some(allowed) && <p className="mt-4 px-3 text-[11px] font-semibold uppercase tracking-wide text-sidebar/70">Cuenta</p>}
          {accountModules.filter(allowed).map(moduleEntry).map(navLink)}
        </nav>
      </div>
      <div className="grid gap-3 border-t border-sidebar/15 p-4">
        <div className="flex items-center gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-white text-xs font-bold text-sidebar">{session.full_name.split(" ").slice(0, 2).map((word) => word[0]).join("")}</span>
          <div className="min-w-0 flex-1"><div className="truncate text-[13px] font-semibold" title={session.full_name}>{session.full_name}</div><div className="truncate text-xs text-sidebar/80">{displayRole}</div></div>
          <Button variant="ghost" className="px-2 text-sidebar hover:bg-white/70 hover:text-sidebar" aria-label="Cerrar sesión" onClick={() => logout().catch((error: Error) => setLogoutError(error.message))}><SolarIcon name="logout-2" /></Button>
        </div>
        {session.tenant && <span className="w-fit rounded-full bg-white px-2.5 py-1 text-[11px] font-semibold text-sidebar">Plan {session.tenant.plan_name}</span>}
        {logoutError && <p className="notice-error" role="alert">{logoutError}</p>}
      </div>
    </aside>
    <div className="min-w-0">
      <header ref={header} className="sticky top-0 z-20 border-b border-line bg-white">
        <div className="mx-auto flex min-h-[70px] max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <Button variant="ghost" className="size-11 px-0 lg:hidden" aria-label="Abrir menú" aria-controls="client-sidebar" aria-expanded={drawer} onClick={() => setDrawer(true)}><SolarIcon name="hamburger-menu" /></Button>
            <div><h1 className="max-sm:text-xl">{operation ? entryLabel(operation) : financeDetail ? financeSection?.label : labels[module]}</h1><div className="text-xs text-muted">{session.tenant?.company_name}</div></div>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            {visibleFilters && <Button variant="outline" className="sm:hidden" aria-expanded={filtersOpen} aria-controls="portal-filters"
              onClick={() => setFiltersOpen(!filtersOpen)}>Filtros<SolarIcon name="alt-arrow-down" size={16} /></Button>}
            {visibleFilters && <div id="portal-filters" className={cn("flex flex-wrap items-center gap-2.5", !filtersOpen && "max-sm:hidden")}>
              <details key={pathname} className="relative" onKeyDown={(event) => {
                if (event.key === "Escape" && event.currentTarget.open) {
                  event.preventDefault();
                  event.currentTarget.open = false;
                  event.currentTarget.querySelector("summary")?.focus();
                }
              }}>
                <summary className="pill list-none"><SolarIcon name="calendar" />
                  <span>{filters.start === firstOfMonth && filters.end === today ?
                    `Este mes · ${new Intl.DateTimeFormat("es-VE", { month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(today))}` :
                    `${localDate(filters.start)} – ${localDate(filters.end)}`}</span><SolarIcon name="alt-arrow-down" />
                </summary>
                <form className="card absolute top-full left-0 z-10 mt-2 grid w-72 max-w-[calc(100vw_-_2rem)] gap-3"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const fields = new FormData(event.currentTarget);
                    const dates = { start: String(fields.get("start")), end: String(fields.get("end")) };
                    setDraft(dates);
                    setFilters({ ...filters, ...dates });
                    const picker = event.currentTarget.closest("details");
                    if (picker) picker.open = false;
                    picker?.querySelector("summary")?.focus();
                  }}>
                  <label className="field-label">Desde<input name="start" type="date" className="field min-w-0" required value={draft.start} max={draft.end} onChange={(event) => setDraft({ ...draft, start: event.target.value })} /></label>
                  <label className="field-label">Hasta<input name="end" type="date" className="field min-w-0" required value={draft.end} min={draft.start} max={today} onChange={(event) => setDraft({ ...draft, end: event.target.value })} /></label>
                  <Button type="submit">Aplicar período</Button>
                </form>
              </details>
              {(mixedReports || session.companies.length > 1) && <label className="pill max-w-[230px]"><SolarIcon name="buildings-2" />
                <select className="max-w-[185px] bg-transparent" aria-label="Filtrar por razón social" value={activeFilters.company}
                  onChange={(event) => setFilters({ ...filters, company: event.target.value, warehouse: "" })}>
                  <option value="">{mixedReports ? "ERP externo · Todas" : "Todas las razones sociales"}</option>
                  {mixedReports && <option value="operations">KÓRTEX ERP e históricos</option>}
                  {session.companies.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
                </select>
              </label>}
              <label className="pill max-w-[230px]"><SolarIcon name="garage" /><select className="max-w-[185px] bg-transparent" aria-label="Filtrar por almacén"
                value={activeFilters.warehouse} onChange={(event) => setFilters({ ...filters, warehouse: event.target.value })}>
                <option value="">Todos los almacenes</option>{warehouses.map((warehouse) => <option key={warehouse}>{warehouse}</option>)}
              </select></label>
              {hasDualChannels && <label className="pill"><SolarIcon name="graph-up" /><select className="bg-transparent" aria-label="Canal de venta"
                value={filters.channel} onChange={(event) => setFilters({ ...filters, channel: event.target.value as Filters["channel"] })}>
                <option value="">Todos</option>
                <option value="wholesale">{channelLabels.wholesale}</option>
                <option value="retail">{channelLabels.retail}</option>
              </select></label>}
            </div>}
            {tour.available && <Button variant="outline" onClick={tour.start}><SolarIcon name="play" />¿Cómo funciona?</Button>}
            <span role="status" className={cn("pill", (simulated || status === "healthy") && "border-transparent bg-teal-soft text-[#005049]", !simulated && status === "error" && "border-transparent bg-crimson-soft text-[#920028]", !simulated && status === "syncing" && "border-transparent bg-brand-soft text-primary")}
              title={!simulated && lastSync ? `Última copia publicada: ${new Date(lastSync).toLocaleString("es-VE")}` : undefined}>
              <span className={cn("size-2 rounded-full bg-slate-400", (simulated || status === "healthy") && "bg-teal", !simulated && status === "error" && "bg-crimson", !simulated && status === "syncing" && "bg-primary motion-safe:animate-pulse")} />
              {native || session.native_reports ? "KÓRTEX ERP" : syncLabel}
            </span>
          </div>
        </div>
        {module === "finanzas" && !operation && session.modules.includes(module) && <nav aria-label="Secciones de Finanzas" className="lg:hidden">{financeNavigation(false)}</nav>}
      </header>
      <FilterContext.Provider value={activeFilters}>
        {(!operation || spaces.operacion.includes(operation)) && (session.modules.includes(module) || (module === "clientes" && lockedCustomers))
          ? children : <main className="workspace"><p className="empty">Este módulo no está disponible para tu cuenta.</p></main>}
      </FilterContext.Provider>
      {tour.element}
    </div>
  </div>;
}
