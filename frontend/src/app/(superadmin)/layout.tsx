import { SessionGuard } from "@/components/layout/session";

export default function Layout({ children }: { children: React.ReactNode }) {
  return <SessionGuard admin>{children}</SessionGuard>;
}
