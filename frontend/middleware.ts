/**
 * Exige login em todo o app, exceto entrar, pedir acesso, os links de convite (cadastro e
 * redefinição de senha) e as páginas legais (que a Meta precisa acessar).
 */

import { NextResponse, type NextRequest } from "next/server";
import { SESSION_COOKIE, verifySessionToken } from "@/lib/session";

const PUBLIC_PATHS = [
  "/entrar",
  "/solicitar-acesso",
  "/login", // só para o redirecionamento de next.config.mjs não depender de sessão
  "/cadastro",
  "/redefinir-senha",
  "/api/auth/",
  "/privacidade",
  "/exclusao-de-dados",
];

function isPublic(pathname: string): boolean {
  return PUBLIC_PATHS.some((p) =>
    p.endsWith("/") ? pathname.startsWith(p) : pathname === p || pathname.startsWith(`${p}/`),
  );
}

export async function middleware(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  if (isPublic(pathname)) return NextResponse.next();

  const session = await verifySessionToken(
    req.cookies.get(SESSION_COOKIE)?.value,
    process.env.SESSION_SECRET,
  );
  if (session) return NextResponse.next();

  // Chamadas de API recebem 401; páginas são redirecionadas ao login.
  if (pathname.startsWith("/api/")) {
    return NextResponse.json({ detail: "Não autenticado" }, { status: 401 });
  }
  const url = req.nextUrl.clone();
  url.pathname = "/entrar";
  url.search = `?next=${encodeURIComponent(pathname + search)}`;
  return NextResponse.redirect(url);
}

export const config = {
  // Tudo, menos assets do Next e arquivos estáticos com extensão.
  matcher: ["/((?!_next/static|_next/image|favicon.ico|.*\\.[a-zA-Z0-9]+$).*)"],
};
