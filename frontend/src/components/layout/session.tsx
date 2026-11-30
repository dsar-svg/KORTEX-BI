"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError, landing, type Session } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { KortexSpinner } from "@/components/ui/kortex-spinner";

const Context = createContext<Session | null>(null);

export function useSession() {
  const session = useContext(Context);
  if (!session) throw new Error("SessionProvider es obligatorio.");
  return session;
}

export function SessionGuard({ children, admin = false }: { children: ReactNode; admin?: boolean }) {
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const router = useRouter();
  useEffect(() => {
    const controller = new AbortController();
    api<Session>("/auth/me", { signal: controller.signal }).then((profile) => {
      if (profile.must_change_password || (profile.role === "superadmin") !== admin) router.replace(landing(profile));
      else setSession(profile);
    }).catch((issue: unknown) => {
      if (controller.signal.aborted) return;
      if (issue instanceof ApiError && issue.status === 401) router.replace("/login");
      else setError(issue instanceof Error ? issue.message : "No se pudo validar la sesión.");
    });
    return () => controller.abort();
  }, [admin, router]);
  const tenantId = session?.tenant?.id;
  const planTier = session?.tenant?.plan_tier;
  const lastSync = session?.sync?.last_sync_at ?? null;
  useEffect(() => {
    if (!tenantId) return;
    const controller = new AbortController();
    let pending = false;
    async function refreshSync() {
      if (pending || document.hidden || controller.signal.aborted) return;
      pending = true;
      try {
        const sync = await api<Session["sync"]>("/auth/sync", { signal: controller.signal });
        if ((sync?.last_sync_at ?? null) !== lastSync || (sync?.plan_tier && sync.plan_tier !== planTier)) {
          const profile = await api<Session>("/auth/me", { signal: controller.signal });
          if (!controller.signal.aborted) {
            if (profile.must_change_password || (profile.role === "superadmin") !== admin) router.replace(landing(profile));
            else setSession(profile);
          }
        } else if (!controller.signal.aborted) {
          setSession((previous) => previous && previous.tenant?.id === tenantId && (
            previous.sync?.status !== sync?.status || previous.sync?.sales_rules_revision !== sync?.sales_rules_revision
          )
            ? { ...previous, sync } : previous);
        }
      } catch (issue) {
        if (!controller.signal.aborted && issue instanceof ApiError && issue.status === 401) router.replace("/login");
      } finally {
        pending = false;
      }
    }
    const interval = window.setInterval(refreshSync, 25_000 + Math.random() * 10_000);
    document.addEventListener("visibilitychange", refreshSync);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", refreshSync);
      controller.abort();
    };
  }, [admin, lastSync, planTier, router, tenantId]);
  if (error) return <main className="workspace space-y-4"><p role="alert" className="notice-error">{error}</p><Button onClick={() => router.replace("/login")}>Volver al acceso</Button></main>;
  if (!session) return <main className="grid min-h-dvh place-items-center p-4"><KortexSpinner label="Validando sesión..." /></main>;
  return <Context.Provider value={session}>{children}</Context.Provider>;
}

export function useLogout() {
  const router = useRouter();
  return async () => {
    await api("/auth/logout", { method: "POST" });
    router.replace("/login");
  };
}
