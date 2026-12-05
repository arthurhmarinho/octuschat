"use client";

import { useEffect, useSyncExternalStore } from "react";

export type User = {
  id: number;
  email: string;
  name: string;
  is_admin: boolean;
  must_change_password: boolean;
};

/** `failed` = a busca não teve resposta (diferente de "ninguém logado"). */
type State = { user: User | null; resolved: boolean; failed: boolean };

const SERVER_STATE: State = { user: null, resolved: false, failed: false };
let state: State = SERVER_STATE;
const listeners = new Set<() => void>();
let loading: Promise<void> | null = null;

function set(next: State) {
  state = next;
  listeners.forEach((l) => l());
}

/** Busca o usuário logado (`/api/auth/me`). */
export async function refreshUser(): Promise<void> {
  try {
    const r = await fetch("/api/auth/me", { cache: "no-store" });
    if (r.status === 401) return set({ user: null, resolved: true, failed: false });
    if (!r.ok) throw new Error(String(r.status));
    set({ user: await r.json(), resolved: true, failed: false });
  } catch {
    // sem resposta: a tela segue com o que tinha
    set({ user: state.user, resolved: true, failed: true });
  }
}

/** "Tentar de novo": sem usuário para mostrar, volta ao carregamento. */
export function retryUser(): Promise<void> {
  if (!state.user) set(SERVER_STATE);
  return refreshUser();
}

/** Atualiza o usuário em memória (ex.: depois de trocar a senha). */
export function setUser(user: User): void {
  set({ user, resolved: true, failed: false });
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useUser() {
  const snap = useSyncExternalStore(subscribe, () => state, () => SERVER_STATE);
  useEffect(() => {
    if (!loading) loading = refreshUser();
  }, []);
  return { user: snap.user, resolved: snap.resolved, failed: snap.failed };
}
