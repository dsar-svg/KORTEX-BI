import type { Metadata } from "next";
import { LandingPage } from "@/components/landing/landing-page";

export const metadata: Metadata = {
  title: "KÓRTEX · Claridad en tus datos.",
  description: "Analítica ERP de ventas, márgenes, inventario y cartera. Prueba el simulador de caja para ventas financiadas con datos ficticios.",
};

export default function Home() {
  return <LandingPage />;
}
