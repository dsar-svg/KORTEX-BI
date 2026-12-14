import { NextRequest, NextResponse } from "next/server";
import { commissionsPath, purchasesPath, receivablesPath, routes } from "@/lib/api";

const clientPages = new Set([...Object.values(routes), receivablesPath, purchasesPath, commissionsPath]);

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const root = `/${pathname.split("/")[1]}`;
  const surface = process.env.KORTEX_SURFACE;
  if (surface === "landing") {
    if (pathname === "/login") {
      const portal = process.env.KORTEX_PORTAL_URL ?? "https://app.kortexbi.tech";
      return NextResponse.redirect(new URL("/login", portal));
    }
    return pathname === "/" || root === "/legal"
      ? NextResponse.next()
      : new NextResponse(null, { status: 404 });
  }
  if ((surface === "client" || surface === "admin") && pathname === "/") {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  const unavailable = (surface === "client" && root === "/superadmin") ||
    (surface === "admin" && clientPages.has(root));
  return unavailable ? new NextResponse(null, { status: 404 }) : NextResponse.next();
}

export const config = {
  matcher: ["/((?!api/|_next/|images/|videos/|favicon\\.ico|icon\\.png).*)"],
};
