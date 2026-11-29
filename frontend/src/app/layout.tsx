import type { Metadata } from "next";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "./globals.css";
import { slogan } from "@/components/layout/kortex-logo";

export const metadata: Metadata = {
  title: "KÓRTEX",
  description: slogan,
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="es"><body>{children}</body></html>;
}
