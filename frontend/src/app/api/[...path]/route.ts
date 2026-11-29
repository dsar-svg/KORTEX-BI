import { NextRequest, NextResponse } from "next/server";

const cookie = "kortex_session";
type Context = { params: Promise<{ path: string[] }> };

async function proxy(request: NextRequest, context: Context) {
  const path = (await context.params).path.map(encodeURIComponent).join("/");
  const origin = request.headers.get("origin");
  if (request.method !== "GET" && origin) {
    let host: string | undefined;
    try { host = new URL(origin).host; } catch { /* Un origen opaco no puede modificar la sesión. */ }
    if (!host || host !== request.headers.get("host")) {
      return NextResponse.json({ detail: "Origen inválido." }, { status: 403 });
    }
  }
  if (path === "auth/logout" && request.method === "POST") {
    const response = new NextResponse(null, { status: 204 });
    response.cookies.delete(cookie);
    return response;
  }
  const backend = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  const headers = new Headers({ "Content-Type": "application/json", Accept: "application/json" });
  const token = request.cookies.get(cookie)?.value;
  if (token) headers.set("Authorization", `Bearer ${token}`);
  try {
    const upstream = await fetch(`${backend}/api/${path}${request.nextUrl.search}`, {
      method: request.method,
      headers,
      body: request.method === "GET" ? undefined : await request.text() || undefined,
      cache: "no-store",
      redirect: "manual",
    });
    if (path === "auth/login" && request.method === "POST" && upstream.ok) {
      const data = await upstream.json() as { access_token: string };
      const response = NextResponse.json({ authenticated: true });
      response.cookies.set(cookie, data.access_token, {
        httpOnly: true, sameSite: "strict", secure: request.nextUrl.protocol === "https:", path: "/", maxAge: 28800,
      });
      return response;
    }
    return new NextResponse(upstream.body, {
      status: upstream.status,
      headers: { "Content-Type": upstream.headers.get("content-type") ?? "application/json", "Cache-Control": "no-store" },
    });
  } catch {
    return NextResponse.json({ detail: "La API de KÓRTEX no está disponible." }, { status: 503 });
  }
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH };
