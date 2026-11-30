import { NextRequest, NextResponse } from "next/server";
import { routes } from "@/lib/api";

const clientPages = new Set(Object.values(routes));

export function proxy(request: NextRequest) {
  const root = `/${request.nextUrl.pathname.split("/")[1]}`;
  const surface = process.env.KORTEX_SURFACE;
  if (surface === "admin" && request.nextUrl.pathname === "/") {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  const unavailable = (surface === "client" && root === "/superadmin") ||
    (surface === "admin" && clientPages.has(root));
  return unavailable ? new NextResponse(null, { status: 404 }) : NextResponse.next();
}

export const config = {
  matcher: ["/((?!api/|_next/|images/|videos/|favicon\\.ico|icon\\.png).*)"],
};
