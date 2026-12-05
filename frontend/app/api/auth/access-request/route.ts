import { NextResponse } from "next/server";
import { failDelay } from "@/lib/authServer";
import { SECRET_HEADER, backendBase, backendTimeout, isTimeout } from "@/lib/backend";

export const runtime = "nodejs";

/** Recusas do backend cujo `detail` a tela pode mostrar (campo inválido, limite, fechado). */
const SHOWN = [422, 429, 503];
const CLIENT_IP_HEADER = "X-Octus-Client-IP";

/** IP de quem pediu: o primeiro de `x-forwarded-for` (a Vercel preenche), senão `x-real-ip`. */
function clientIp(req: Request): string {
  const forwarded = req.headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  return forwarded || req.headers.get("x-real-ip")?.trim() || "";
}

const str = (v: unknown) => (typeof v === "string" ? v : "");

/**
 * Pedido público de acesso. O campo invisível `website` é o honeypot: se vier
 * preenchido, responde sucesso e nem chama o backend. O IP segue para o backend
 * (que guarda só o hash) para limitar pedidos por hora.
 */
export async function POST(req: Request) {
  const apiSecret = process.env.BACKEND_API_SECRET;
  if (!apiSecret) {
    return NextResponse.json({ detail: "Pedido de acesso não configurado." }, { status: 500 });
  }

  let body: Record<string, unknown> = {};
  try {
    body = (await req.json()) ?? {};
  } catch {
    /* corpo inválido: o backend recusa os campos vazios */
  }

  if (str(body.website).trim() !== "") return NextResponse.json({ ok: true }, { status: 202 });

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    [SECRET_HEADER]: apiSecret,
  };
  const ip = clientIp(req);
  if (ip) headers[CLIENT_IP_HEADER] = ip;

  let upstream: Response;
  try {
    upstream = await fetch(`${backendBase()}/access-requests`, {
      method: "POST",
      headers,
      body: JSON.stringify({
        name: str(body.name),
        email: str(body.email),
        ig_username: str(body.ig_username),
        message: str(body.message) || null,
      }),
      cache: "no-store",
      signal: backendTimeout(),
    });
  } catch (err) {
    await failDelay();
    return isTimeout(err)
      ? NextResponse.json(
          { detail: "O servidor demorou para responder. Tente enviar de novo" },
          { status: 504 },
        )
      : NextResponse.json(
          { detail: "Não foi possível enviar. Verifique a conexão" },
          { status: 502 },
        );
  }

  if (upstream.ok) return NextResponse.json({ ok: true }, { status: 202 });

  await failDelay();
  if (SHOWN.includes(upstream.status)) {
    const data = await upstream.json().catch(() => ({}));
    // 422 do FastAPI sem mensagem nossa vem como lista: cai no texto genérico.
    const detail =
      typeof data?.detail === "string" ? data.detail : "Confira os campos e tente de novo";
    return NextResponse.json({ detail }, { status: upstream.status });
  }
  return NextResponse.json(
    { detail: "Não foi possível enviar. Tente de novo em instantes" },
    { status: 502 },
  );
}
