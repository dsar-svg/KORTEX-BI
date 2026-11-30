import type { Metadata } from "next";
import { LandingPage } from "@/components/landing/landing-page";

export const metadata: Metadata = {
  title: "KÓRTEX · Claridad en tus datos.",
  description: "Analítica ERP para pymes y empresas con varias sedes. Consulta ventas, márgenes, inventario y cartera desde un panel conectado en modo de solo lectura.",
};

export default function Home() {
  return <LandingPage />;
}
