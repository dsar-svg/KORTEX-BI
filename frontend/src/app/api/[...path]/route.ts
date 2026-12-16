import { NextRequest, NextResponse } from "next/server";

// Operación (almacen, facturacion, cxc, compras, financiamiento, migracion) también vive en el portal del cliente.
const clientRoutes = new Set(["analytics", "agent", "billing", "team", "settings", "almacen", "facturacion", "cxc", "compras", "comisiones", "financiamiento", "depositos", "migracion", "tesoreria"]);
const MAX_EXPORT_BYTES = 1_000_000;
type Context = { params: Promise<{ path: string[] }> };

async function readExportBody(request: NextRequest): Promise<ArrayBuffer | null> {
  if (Number(request.headers.get("content-length") ?? 0) > MAX_EXPORT_BYTES) return null;
  if (!request.body) return new ArrayBuffer(0);
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > MAX_EXPORT_BYTES) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const buffer = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) { buffer.set(chunk, offset); offset += chunk.byteLength; }
  return buffer.buffer;
}

async function proxy(request: NextRequest, context: Context) {
  const surface = process.env.KORTEX_SURFACE;
  if (surface === "landing") {
    return NextResponse.json({ detail: "Ruta no disponible." }, { status: 404 });
  }
  const { path: segments } = await context.params;
  const customerDetail = segments.length === 3 && segments[0] === "analytics" && segments[1] === "clientes";
  if (segments.some((segment, index) => !segment || segment === "." || segment === ".." ||
      (/[/\\]/.test(segment) && !(customerDetail && index === 2)))) {
    return NextResponse.json({ detail: "Ruta inválida." }, { status: 404 });
  }
  const path = segments.map(encodeURIComponent).join("/");
  const split = surface === "client" || surface === "admin";
  const digest = path === "integrations/n8n/pending-digests" && request.method === "GET" && surface !== "admin";
  if (split && segments[0] !== "auth" && path !== "health" &&
      !digest && !(surface === "admin" ? segments[0] === "superadmin" : clientRoutes.has(segments[0]))) {
    return NextResponse.json({ detail: "Ruta no disponible." }, { status: 404 });
  }
  const cookie = surface === "admin" ? "kortex_admin_session" : "kortex_session";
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
  const headers = new Headers({ "Content-Type": request.headers.get("content-type") ?? "application/json", Accept: "application/json" });
  if (digest) {
    const key = request.headers.get("X-N8N-API-KEY");
    if (key) headers.set("X-N8N-API-KEY", key);
  }
  const token = request.cookies.get(cookie)?.value;
  if (token && !digest) headers.set("Authorization", `Bearer ${token}`);
  try {
    // arrayBuffer y no text(): los archivos Excel son binarios. Compras acota el stream antes de bufferizar.
    let body: ArrayBuffer | null = null;
    if (request.method !== "GET") {
      if (path === "compras/exportar" || path === "financiamiento/exportar") {
        const limited = await readExportBody(request);
        if (limited === null) return NextResponse.json({ detail: "El documento supera 1 MB." }, { status: 413 });
        body = limited;
      } else {
        body = await request.arrayBuffer();
      }
    }
    const upstream = await fetch(`${backend}/api/${path}${request.nextUrl.search}`, {
      method: request.method,
      headers,
      body: body?.byteLength ? body : undefined,
      cache: "no-store",
      redirect: "manual",
    });
    if ((path === "auth/login" || path === "auth/change-password") && request.method === "POST" && upstream.ok) {
      const data = await upstream.json() as { access_token: string };
      if (split) {
        const profile = await fetch(`${backend}/api/auth/me`, {
          headers: { Authorization: `Bearer ${data.access_token}` }, cache: "no-store",
        });
        if (!profile.ok) {
          return NextResponse.json({ detail: "No se pudo validar la sesión." }, { status: 503 });
        }
        const { role } = await profile.json() as { role: string };
        if ((role === "superadmin") !== (surface === "admin")) {
          return NextResponse.json({ detail: "Esta cuenta no tiene acceso a este portal." }, { status: 403 });
        }
      }
      const response = NextResponse.json({ authenticated: true });
      response.cookies.set(cookie, data.access_token, {
        httpOnly: true, sameSite: "strict",
        secure: process.env.KORTEX_SECURE_COOKIES === "true" || request.nextUrl.protocol === "https:",
        path: "/", maxAge: 28800,
      });
      return response;
    }
    const responseHeaders = new Headers({ "Content-Type": upstream.headers.get("content-type") ?? "application/json", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" });
    const disposition = upstream.headers.get("Content-Disposition");
    if (disposition) responseHeaders.set("Content-Disposition", disposition);
    return new NextResponse(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return NextResponse.json({ detail: "La API de KÓRTEX no está disponible." }, { status: 503 });
  }
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };
