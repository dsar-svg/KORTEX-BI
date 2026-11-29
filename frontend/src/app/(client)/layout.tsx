import { ClientShell } from "@/components/layout/client-shell";
import { SessionGuard } from "@/components/layout/session";

export default function Layout({ children }: { children: React.ReactNode }) {
  return <SessionGuard><ClientShell>{children}</ClientShell></SessionGuard>;
}
