import type { SolarIconName } from "@/components/ui/solar-icon";

export const whatsappBusiness = "584127566587";

export const navigation = [
  { href: "#como-funciona", label: "Cómo Funciona" },
  { href: "#modulos", label: "Módulos" },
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
  { id: "pulso", icon: "chart-square", name: "Pulso Ejecutivo & Flujo de Caja", text: "Consulta ventas netas, margen bruto, cartera vencida y liquidez desde una sola vista." },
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
    name: "Pulso", monthly: 69, annual: 690, icon: "chart-square",
    description: "Para pymes y equipos que quieren revisar ventas y cobranza desde una sola sede.",
    features: ["1 razón social", "Sincronización cada 24 h", "Pulso Ejecutivo", "Ventas Top 10", "Cartera Vencida", "Hasta 3 usuarios"],
  },
  {
    name: "Brújula", monthly: 139, annual: 1390, icon: "graph-up", featured: true,
    description: "Para pymes en crecimiento que necesitan comparar canales y controlar su inventario.",
    features: ["Hasta 2 razones sociales", "Sincronización cada 4 h", "Canal Mayor vs. Detal", "Inventario y Rotación", "Inteligencia de Clientes", "Resúmenes semanales por correo", "Hasta 10 usuarios"],
  },
  {
    name: "Estratega", monthly: 249, annual: 2490, icon: "stars",
    description: "Para equipos que quieren consultar sus datos con IA y recibir alertas oportunas.",
    features: ["Hasta 5 razones sociales", "Sincronización cada 30 min", "Agente Estratega (IA ilimitada)", "Alertas en tiempo real", "Usuarios ilimitados", "Soporte VIP"],
  },
];

export const setup = [
  ["Odoo / Nube", "$150"],
  ["Profit Plus / SQL Local", "$280"],
  ["Legacy / Saint", "$400"],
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
