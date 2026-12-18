import type { Metadata } from "next";
import { LandingPage } from "@/components/landing/landing-page";

export const metadata: Metadata = {
  title: "KÓRTEX ERP · Software de gestión para comercios y distribuidoras",
  description: "Gestiona ventas, compras, inventario y cobros con KÓRTEX ERP. Explora los reportes de margen y caja, compara planes y solicita una demostración.",
};

export default function Home() {
  return <LandingPage />;
}
