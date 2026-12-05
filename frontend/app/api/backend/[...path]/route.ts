/**
 * Proxy autenticado para o backend FastAPI.
 *
 * Confere a sessão e injeta, server-side, o segredo da API (BACKEND_API_SECRET)
 * e o usuário da sessão (`X-Octus-User`). Nenhum dos dois chega ao browser, e
 * um `X-Octus-User` enviado pelo browser nunca é repassado (só `content-type` e
 * `accept` passam).
 */

import { cookies } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";
import {
  SECRET_HEADER,
  SLOW_DETAIL,
  USER_HEADER,
  backendBase,
  backendTimeout,
  isTimeout,
} from "@/lib/backend";
import { SESSION_COOKIE, verifySessionToken } from "@/lib/session";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// Headers da request repassados ao backend.
const FORWARD_REQ = ["content-type", "accept"];
// Headers da resposta repassados ao browser (content-encoding/length ficam de
// fora: o fetch já descomprimiu o corpo).
const FORWARD_RES = ["content-type", "location", "cache-control", "server-timing"];

async function proxy(
  req: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
) {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  const session = await verifySessionToken(token, process.env.SESSION_SECRET);
  if (!session) {
    return NextResponse.json({ detail: "Não autenticado" }, { status: 401 });
  }

  const secret = process.env.BACKEND_API_SECRET;
  if (!secret) {
    return NextResponse.json(
      { detail: "BACKEND_API_SECRET não configurado no frontend." },
      { status: 500 },
    );
  }

  const { path } = await params;
  const target = `${backendBase()}/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;

  const headers = new Headers({ [SECRET_HEADER]: secret, [USER_HEADER]: String(session.uid) });
  for (const h of FORWARD_REQ) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }

  const hasBody = !["GET", "HEAD"].includes(req.method);
  let upstream: Response;
  const started = performance.now();
  try {
    upstream = await fetch(target, {
      method: req.method,
      headers,
      body: hasBody ? await req.arrayBuffer() : undefined,
      // Redirects (ex.: /instagram/connect → tela da Meta) vão para o browser.
      redirect: "manual",
      cache: "no-store",
      signal: backendTimeout(),
    });
  } catch (err) {
    return isTimeout(err)
      ? NextResponse.json({ detail: SLOW_DETAIL }, { status: 504 })
      : NextResponse.json({ detail: "Backend indisponível" }, { status: 502 });
  }

  // Server-Timing: `proxy` é a ida e volta Vercel → Render; `app` e `db`, que
  // vêm do backend, são o tempo lá dentro.
  const roundTrip = performance.now() - started;
  const resHeaders = new Headers();
  for (const h of FORWARD_RES) {
    const v = upstream.headers.get(h);
    if (v) resHeaders.set(h, v);
  }
  resHeaders.append("server-timing", `proxy;dur=${roundTrip.toFixed(1)}`);
  const noBody = upstream.status === 204 || upstream.status === 304;
  return new NextResponse(noBody ? null : upstream.body, {
    status: upstream.status,
    headers: resHeaders,
  });
}

export {
  proxy as GET,
  proxy as POST,
  proxy as PUT,
  proxy as PATCH,
  proxy as DELETE,
};
