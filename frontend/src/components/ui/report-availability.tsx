"use client";

import { useSession } from "@/components/layout/session";
import { KortexSpinner } from "@/components/ui/kortex-spinner";

export function ReportAvailability() {
  const { sync } = useSession();
  return <div className="empty" role="status">
    {sync?.status === "syncing" ? <KortexSpinner label="Preparando la primera copia de este alcance…" />
      : sync?.status === "error" ? "La sincronización falló antes de publicar datos para este alcance."
        : "Aún no hay una copia sincronizada para este alcance."}
  </div>;
}
