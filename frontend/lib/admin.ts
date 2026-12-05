"use client";

import { useEffect, useSyncExternalStore } from "react";

/** Chama o backend pelo proxy; erro vira exceção com a mensagem para a tela. */
export async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/backend${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new Error("Verifique a conexão e tente de novo");
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "Não foi possível concluir");
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const signupUrl = (token: string) => `${window.location.origin}/cadastro?c=${token}`;
export const resetUrl = (token: string) => `${window.location.origin}/redefinir-senha?c=${token}`;

// ── Pedidos de acesso ───────────────────────────────────────

export type Stage =
  | "pending"
  | "rejected"
  | "approved_link"
  | "approved_meta"
  | "signed_up"
  | "active"
  | "invite_expired";

export type AccessRequest = {
  id: number;
  name: string;
  email: string;
  ig_username: string;
  message: string | null;
  status: "pending" | "approved" | "rejected";
  stage: Stage;
  created_at: string;
  decided_at: string | null;
  admin_note: string | null;
  invite_id: number | null;
  invite_expires_at: string | null;
  meta_tester_added: boolean;
  has_account: boolean;
  user_id: number | null;
  instagram_connected: string | null;
};

export type AccessRequestWithToken = { request: AccessRequest; token: string };

export type AdminSummary = {
  pending_requests: number;
  approved_waiting_meta: number;
  waiting_signup: number;
  users_total: number;
  users_without_instagram: number;
  accounts_needing_reconnect: number;
  config_problems: string[];
  requests_closed: boolean;
  meta_roles_url: string | null;
};

export const instagramUrl = (ig: string) => `https://www.instagram.com/${ig}/`;

/** Sem META_ROLES_URL no backend, cai na lista de apps da Meta. */
export const rolesUrl = (metaRolesUrl: string | null) =>
  metaRolesUrl ?? "https://developers.facebook.com/apps/";

export const MANAGE_ACCESS_URL = "https://www.instagram.com/accounts/manage_access/";

/** Texto pronto para mandar a quem pediu (e-mail ou DM). */
export function inviteMessage(r: Pick<AccessRequest, "name" | "ig_username">, link: string): string {
  const first = r.name.trim().split(/\s+/)[0] || r.name;
  return [
    `Oi, ${first}! Seu acesso ao Octus Chat foi liberado.`,
    "",
    `1. Aceite o convite de testador no Instagram: Configurações → Apps e sites (${MANAGE_ACCESS_URL}). A conta @${r.ig_username} precisa ser profissional (Criador ou Empresa).`,
    `2. Crie sua conta pelo link (vale por 7 dias e serve uma vez):`,
    link,
  ].join("\n");
}

export const MAIL_SUBJECT = "Seu acesso ao Octus Chat";

export const mailtoHref = (to: string, body: string) =>
  `mailto:${encodeURIComponent(to)}?subject=${encodeURIComponent(MAIL_SUBJECT)}&body=${encodeURIComponent(body)}`;

// ── Resumo (números do /admin e da sidebar) ────────────────

type SummaryState = { summary: AdminSummary | null; failed: boolean };
let state: SummaryState = { summary: null, failed: false };
const SERVER: SummaryState = { summary: null, failed: false };
const listeners = new Set<() => void>();
let inflight: Promise<void> | null = null;

function set(next: SummaryState) {
  state = next;
  listeners.forEach((l) => l());
}

/** Busca o resumo de novo. Chamadas simultâneas dividem a mesma requisição. */
export function refreshAdminSummary(): Promise<void> {
  if (!inflight) {
    inflight = call<AdminSummary>("/admin/summary")
      .then((summary) => set({ summary, failed: false }))
      .catch(() => set({ summary: state.summary, failed: true }))
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}

/** O resumo do admin; `enabled=false` não busca nada (usuário comum). */
export function useAdminSummary(enabled = true) {
  const snap = useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
    () => SERVER,
  );
  useEffect(() => {
    if (enabled) refreshAdminSummary();
  }, [enabled]);
  return snap;
}
