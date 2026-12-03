/**
 * URLs das fotos de perfil. A imagem vem do backend (rotas `/avatar`), não da
 * Meta: a URL da Meta é assinada, expira e pode ser bloqueada pela CDN.
 * `?v=` muda a cada sincronização, para o cache do navegador renovar.
 * Quando a rota responde 404, o <Avatar> cai na inicial.
 */

const BASE = "/api/backend";

function withVersion(url: string, syncedAt: string | null | undefined): string {
  return syncedAt ? `${url}?v=${encodeURIComponent(syncedAt)}` : url;
}

export function accountAvatarUrl(a: {
  ig_user_id: string;
  profile_synced_at?: string | null;
}): string {
  return withVersion(`${BASE}/instagram/accounts/${encodeURIComponent(a.ig_user_id)}/avatar`, a.profile_synced_at);
}

/**
 * `null` quando o contato não tem foto (vai direto para a inicial, sem pedir).
 * `avatar_pending`: ainda sem foto e sem consulta; pedir a rota faz o backend
 * consultar a Meta.
 */
export function contactAvatarUrl(
  c:
    | { id?: number | null; has_avatar?: boolean; avatar_pending?: boolean; profile_synced_at?: string | null }
    | null
    | undefined,
): string | null {
  if (!c || c.id == null || !(c.has_avatar || c.avatar_pending)) return null;
  return withVersion(`${BASE}/contacts/${c.id}/avatar`, c.profile_synced_at);
}
