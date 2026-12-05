"use client";

import { useEffect, useState } from "react";

/** GET que trata resposta de erro (4xx, 5xx, 504) como falha. */
export async function getJson<T>(url: string): Promise<T> {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}

type Result<T> = { token: string; data: T | null; failed: boolean };

/**
 * Busca ligada a uma chave (normalmente o id da conta; `null` = nada a buscar).
 *
 * Só devolve o que é da chave atual: trocar de chave ou chamar `retry` limpa
 * dados, erro e carregamento, e a resposta atrasada de uma chave antiga é
 * ignorada. `loader` não precisa ser estável: só a chave dispara a busca.
 */
export function useLoad<T>(key: string | number | null, loader: () => Promise<T>) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result<T>>({ token: "", data: null, failed: false });
  const token = key === null ? "" : `${attempt}:${key}`;

  useEffect(() => {
    if (!token) return;
    let alive = true;
    loader().then(
      (data) => alive && setResult({ token, data, failed: false }),
      () => alive && setResult({ token, data: null, failed: true }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const current = token !== "" && result.token === token;
  return {
    data: current ? result.data : null,
    failed: current && result.failed,
    loading: token !== "" && !current,
    retry: () => setAttempt((n) => n + 1),
    /** Ajuste local depois de uma ação (ex.: pausar uma automação). */
    update: (change: (data: T) => T) =>
      setResult((r) => (r.data === null ? r : { ...r, data: change(r.data) })),
  };
}
