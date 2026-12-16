import type { SolarIconName } from "@/components/ui/solar-icon";

export const whatsappBusiness = "584127566587";

export const navigation = [
  { href: "#como-funciona", label: "Cómo Funciona" },
  { href: "#modulos", label: "Módulos" },
  { href: "#ventas-financiadas", label: "Ventas financiadas" },
  { href: "#agente-ia", label: "Agente IA" },
  { href: "#planes", label: "Planes y Tarifas" },
];

export const comparisons = [
  ["Exportar reportes manuales cada lunes.", "Sincronización automática desde tu ERP."],
  ["Cruzar a mano las ventas al mayor y al detal.", "Márgenes por canal disponibles al instante."],
  ["Descubrir mercancía que lleva 90 días parada.", "Alertas proactivas de stock y cartera."],
  ["Exponer los márgenes a todo el equipo.", "Permisos granulares para cada rol."],
];

export const modules: { id: string; icon: SolarIconName; name: string; text: string }[] = [
  { id: "pulso", icon: "chart-square", name: "Pulso Ejecutivo y Finanzas", text: "Consulta ventas, margen y cartera. Desde Brújula, sigue los cobros, pagos a proveedores y la proyección de caja; con Estratega, simula atrasos por razón social." },
  { id: "canales", icon: "graph-up", name: "Segmentación Dual Mayor vs. Detal", text: "Compara ventas y márgenes entre el canal mayorista y el mostrador." },
  { id: "inventario", icon: "box", name: "Radar de Inventario y Rotación", text: "Detecta capital inmovilizado por más de 60 días y recibe sugerencias de compra." },
  { id: "clientes", icon: "users-group-rounded", name: "Inteligencia de Clientes", text: "Ubica a tus clientes clave con el Pareto 80/20 y detecta a los recurrentes en riesgo de abandono." },
  { id: "permisos", icon: "shield-check", name: "Control Granular por Roles", text: "Cada vendedor ve su propia cartera. Los márgenes globales quedan reservados a los roles autorizados." },
];

export const plans: {
  name: string;
  monthly: number;
  annual: number;
  description: string;
  icon: SolarIconName;
  features: string[];
  featured?: boolean;
}[] = [
  {
    name: "Pulso", monthly: 105, annual: 1050, icon: "chart-square",
    description: "Para pymes y equipos que quieren revisar ventas y cobranza desde una sola sede.",
    features: ["1 razón social y 1 almacén", "Facturación, venta rápida, compras y caja", "Pulso Ejecutivo y Ventas Top 10", "Cartera vencida (+30 días)", "Días promedio hasta liquidar una factura", "Hasta 3 usuarios"],
  },
  {
    name: "Brújula", monthly: 210, annual: 2100, icon: "graph-up", featured: true,
    description: "Para equipos que necesitan controlar inventario, cobranza y pagos a proveedores.",
    features: [
      "Todo Pulso, hasta 2 razones sociales y múltiples almacenes", "Ventas financiadas y comisiones",
      "Inventario y Rotación · Inteligencia de Clientes", "Proyección de caja a 30 días con datos del ERP",
      "Capital de trabajo: días entre abonos, cobro ponderado por monto y días de pago a proveedores",
      "Agente IA · 100 consultas al mes por empresa", "Resumen semanal y alertas operativas", "Hasta 10 usuarios con roles granulares",
    ],
  },
  {
    name: "Estratega", monthly: 440, annual: 4400, icon: "stars",
    description: "Para grupos que quieren anticipar faltantes de caja y consultar sus datos con IA.",
    features: [
      "Todo Brújula, hasta 5 razones sociales y múltiples almacenes", "Mayor y detal incluidos",
      "Planificador de Caja a 30, 60 y 90 días por razón social, con escenarios de atraso",
      "IA · 200 consultas al mes por usuario habilitado, compartidas entre todos", "1.000 consultas adicionales por $20 al mes", "Resumen diario con IA y alertas por anomalías", "Soporte VIP",
    ],
  },
];

export const setup = [
  ["Pulso", "$350"],
  ["Brújula", "$650"],
  ["Estratega", "$1.250"],
];

export const demoQuestions = [
  {
    id: "inventario-sin-rotacion",
    title: "Inventario sin rotación",
    question: "¿Qué mercancía lleva +60 días parada?",
    answer: "Hay $42,480 inmovilizados en estas tres referencias. La referencia A-104 concentra el 45% del total y lleva 96 días sin rotación.",
    columns: ["Producto", "Días", "Capital"],
    rows: [
      { label: "Referencia A-104", detail: 96, amount: 19200 },
      { label: "Referencia B-208", detail: 78, amount: 13800 },
      { label: "Referencia C-314", detail: 64, amount: 9480 },
    ],
    unit: "USD",
  },
  {
    id: "margen-por-canal",
    title: "Margen por canal",
    question: "Compara margen Mayor vs. Detal este mes",
    answer: "El canal al detal reporta un margen bruto del 35.5%, frente al 24.2% al mayor. La diferencia es de 11.3 puntos porcentuales.",
    columns: ["Canal", "Ventas netas", "Margen"],
    rows: [
      { label: "Al Mayor", detail: 112840, amount: 24.2 },
      { label: "Al Detal", detail: 71780, amount: 35.5 },
    ],
    unit: "%",
  },
  {
    id: "cartera-vencida",
    title: "Clientes con mayor mora",
    question: "¿Quiénes son mis 5 clientes con mayor mora?",
    answer: "Estos cinco clientes reúnen $24,760 en cartera vencida. Central Uno tiene el saldo más alto y el atraso más antiguo.",
    columns: ["Cliente", "Días", "Saldo"],
    rows: [
      { label: "Central Uno", detail: 92, amount: 8200 },
      { label: "Grupo Norte", detail: 76, amount: 6100 },
      { label: "Comercial Andina", detail: 63, amount: 4680 },
      { label: "Servicios Orinoco", detail: 49, amount: 3400 },
      { label: "Delta Uno", detail: 37, amount: 2380 },
    ],
    unit: "USD",
  },
];
