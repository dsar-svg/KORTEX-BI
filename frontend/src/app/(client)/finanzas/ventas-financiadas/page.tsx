"use client";

import { useSearchParams } from "next/navigation";
import { CashSimulator } from "@/components/landing/cash-demo";

export default function FinancedSalesPage() {
  const search = useSearchParams();
  return <main className="workspace">
    <CashSimulator portalView={search.get("vista") === "caja" ? "cash" : "sales"} />
  </main>;
}
