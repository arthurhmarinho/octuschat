/** @type {import('next').NextConfig} */

// As chamadas ao backend passam pelo route handler `app/api/backend/[...path]`,
// que confere a sessão e injeta o segredo da API server-side (não usamos
// `rewrites`, que não conseguem adicionar o segredo).
const nextConfig = {
  reactStrictMode: true,
  // Rotas antigas (em inglês) → rotas novas, para favoritos e links já enviados.
  // O Next preserva a query (`?next=`) sozinho.
  async redirects() {
    return [
      { source: "/login", destination: "/entrar", permanent: true },
      { source: "/automations", destination: "/automacoes", permanent: true },
      { source: "/automations/new", destination: "/automacoes/nova", permanent: true },
      { source: "/automations/:id/edit", destination: "/automacoes/:id", permanent: true },
    ];
  },
};

export default nextConfig;
