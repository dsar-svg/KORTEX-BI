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
