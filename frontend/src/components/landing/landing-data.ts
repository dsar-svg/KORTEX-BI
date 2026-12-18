export const whatsappBusiness = "584127566587";
export const money = (value: number) => "$" + String(value).replace(/(\d)(?=(\d{3})+$)/g, "$1.");

// Tarifas de KÓRTEX ERP, en USD. Estratega se factura por usuario.
export const plans = [
  {
    name: "Pulso",
    caption: "Una tienda",
    summary: "Para facturar, controlar la caja y saber quién te debe.",
    price: 105,
    setup: 350,
    included: 3,
    features: [
      "1 razón social y 1 almacén",
      "Venta rápida con pago mixto",
      "Compras y cuentas por pagar",
      "Control de caja, bancos y gastos",
      "Cartera vencida y tiempos de cobro",
      "Resumen ejecutivo y ventas principales",
    ],
    support: "2 sesiones · 2 semanas de apoyo",
  },
  {
    name: "Brújula",
    caption: "Ventas a cuotas",
    summary: "Para proyectar tus cobros y detectar mercancía parada.",
    price: 210,
    setup: 650,
    included: 10,
    features: [
      "Todo lo de Pulso",
      "2 razones sociales y varios almacenes",
      "Cashea, depósitos y comisiones",
      "Proyección de caja a 30 días",
      "Rotación y análisis de clientes",
      "100 consultas de IA al mes por empresa",
      "Alertas y resumen semanal por correo",
    ],
    support: "4 sesiones · 1 mes de apoyo",
  },
  {
    name: "Estratega",
    caption: "Varias sucursales",
    summary: "Para comparar canales y dirigir varias empresas.",
    price: 55,
    setup: 1250,
    included: 8,
    features: [
      "Todo lo de Brújula",
      "Hasta 5 razones sociales",
      "Mayor y detal incluidos",
      "Caja a 30, 60 y 90 días con escenarios",
      "200 consultas mensuales de IA por usuario habilitado, compartidas",
      "Resumen diario y alertas por anomalías",
      "Revisión mensual de resultados",
    ],
    support: "6 sesiones · 1 mes de apoyo y revisión a los 60 días",
  },
] as const;
export type Plan = (typeof plans)[number];
export function estimate(plan: Plan, users: number, annual: boolean, dual: boolean, financing: boolean) {
  const perUser = plan.name === "Estratega";
  const seats = perUser ? Math.max(plan.included, users) : 1;
  const fee = plan.price * seats * (annual ? 10 : 1);
  const setup = (plan.setup + (perUser ? 50 * Math.max(0, users - 10) : 0)) * (annual ? 0.5 : 1);
  const extra = perUser ? 0 : Math.max(0, users - plan.included);
  const extras: [string, number][] = [];
  if (extra) extras.push([extra + (extra === 1 ? " usuario extra" : " usuarios extra"), extra * 8]);
  if (dual && !perUser) extras.push(["Mayor y detal", 30]);
  if (financing && plan.name === "Pulso") extras.push(["Ventas a cuotas", 45]);
  const monthlyExtras = extras.reduce((sum, [, price]) => sum + price, 0);
  const firstYear = fee * (annual ? 1 : 12) + setup + monthlyExtras * 12;
  return { fee, setup, seats, extras, monthlyExtras, firstYear };
}
