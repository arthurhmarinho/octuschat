"use client";

import { useEffect, useSyncExternalStore } from "react";

export type Account = {
  ig_user_id: string;
  username: string | null;
  connected_at: string;
  token_expires_at: string | null;
  /** Última sincronização do @ e da foto (versão do cache do avatar). */
  profile_synced_at: string | null;
  /** A Meta recusou o token (ou ele venceu): a conta precisa ser reconectada. */
  needs_reconnect: boolean;
};

type State = {
  accounts: Account[];
  selectedId: string | null;
  resolved: boolean;
  /** A última busca das contas falhou (as que já havia continuam). */
  failed: boolean;
};

const STORAGE_KEY = "octus.account";
/** Última lista de contas deste navegador: `{accounts}`, sem nenhum segredo. */
const CACHE_KEY = "octus.accounts.v1";

// Estado único do módulo: AppShell e páginas leem a mesma conta atual, então
// trocar no seletor da barra lateral recarrega os dados da página.
const SERVER_STATE: State = { accounts: [], selectedId: null, resolved: false, failed: false };
const listeners = new Set<() => void>();
let loading: Promise<void> | null = null;
// Muda no logout/login: uma busca que já estava no ar não regrava o cache.
let generation = 0;

function set(next: State) {
  state = next;
  listeners.forEach((l) => l());
}

function readSaved(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/** Só os campos de `Account`: nada além disso vai para o navegador. */
const pick = (a: Account): Account => ({
  ig_user_id: a.ig_user_id,
  username: a.username,
  connected_at: a.connected_at,
  token_expires_at: a.token_expires_at,
  profile_synced_at: a.profile_synced_at,
  needs_reconnect: a.needs_reconnect,
});

const isAccounts = (v: unknown): v is Account[] =>
  Array.isArray(v) && v.every((a) => typeof a?.ig_user_id === "string");

function readCache(): Account[] | null {
  try {
    const saved = JSON.parse(window.localStorage.getItem(CACHE_KEY) ?? "null");
    return isAccounts(saved?.accounts) ? saved.accounts.map(pick) : null;
  } catch {
    return null;
  }
}

function writeCache(accounts: Account[]): void {
  try {
    window.localStorage.setItem(CACHE_KEY, JSON.stringify({ accounts: accounts.map(pick) }));
  } catch {
    /* modo privado ou cheio: a próxima carga só espera a lista */
  }
}

/** Chame no logout e depois de entrar: o cache de um usuário não serve a outro. */
export function clearAccountCache(): void {
  generation++;
  try {
    window.localStorage.removeItem(CACHE_KEY);
  } catch {
    /* sem armazenamento não há o que apagar */
  }
}

/** A salva, se ainda existir entre as contas do usuário; senão a primeira. */
export function chooseAccount(accounts: Account[], saved: string | null): string | null {
  return accounts.find((a) => a.ig_user_id === saved)?.ig_user_id ?? accounts[0]?.ig_user_id ?? null;
}

/**
 * No cliente, a lista em cache já vale como resolvida: a página pede os dados
 * na hora, e `refreshAccounts` confere em paralelo.
 */
function initialState(): State {
  if (typeof window === "undefined") return SERVER_STATE;
  const accounts = readCache();
  if (!accounts) return SERVER_STATE;
  return { accounts, selectedId: chooseAccount(accounts, readSaved()), resolved: true, failed: false };
}

let state: State = initialState();

function show(accounts: Account[], failed: boolean): void {
  set({
    accounts,
    selectedId: chooseAccount(accounts, state.selectedId ?? readSaved()),
    resolved: true,
    failed,
  });
}

/** Busca as contas do usuário logado (a API já devolve só as dele). */
export async function refreshAccounts(): Promise<void> {
  const mine = generation;
  try {
    const r = await fetch("/api/backend/instagram/accounts", { cache: "no-store" });
    if (r.status === 401) {
      // Sessão que não vale mais: nada do que está guardado pode aparecer.
      clearAccountCache();
      return show([], false);
    }
    if (!r.ok) throw new Error(String(r.status));
    const accounts: unknown = await r.json();
    if (!isAccounts(accounts)) throw new Error("resposta inesperada");
    if (mine !== generation) return;
    writeCache(accounts);
    show(accounts, false);
  } catch {
    // Rede, 5xx ou 504: fica o que já estava na tela.
    if (mine === generation) show(state.accounts, true);
  }
}

/** "Tentar de novo": sem conta nenhuma para mostrar, volta ao carregamento. */
export function retryAccounts(): Promise<void> {
  if (state.accounts.length === 0) set({ ...state, resolved: false, failed: false });
  return refreshAccounts();
}

/** Junto de outro "Tentar de novo": reconfere as contas se a busca delas falhou. */
export function revalidateAccounts(): void {
  if (state.failed) void refreshAccounts();
}

export function setAccountId(id: string): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, id);
  } catch {
    /* modo privado: vale só nesta aba */
  }
  set({ ...state, selectedId: chooseAccount(state.accounts, id) });
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Hook: contas do usuário e a conta atual (id + username). */
export function useAccount() {
  const snap = useSyncExternalStore(subscribe, () => state, () => SERVER_STATE);

  useEffect(() => {
    if (!loading) loading = refreshAccounts();
  }, []);

  const account = snap.accounts.find((a) => a.ig_user_id === snap.selectedId) ?? null;
  return {
    account,
    accountId: account?.ig_user_id ?? null,
    accounts: snap.accounts,
    setAccountId,
    refreshAccounts,
    resolved: snap.resolved,
    failed: snap.failed,
    /** A busca falhou e não há conta nenhuma para mostrar. */
    unavailable: snap.failed && snap.accounts.length === 0,
  };
}
