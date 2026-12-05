"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { Inbox } from "lucide-react";
import RequestRow, { type Reveal } from "@/components/admin/RequestRow";
import { Button, Card, EmptyState, Note, SkeletonRows, cx, useFeedback } from "@/components/ui";
import { call, refreshAdminSummary, useAdminSummary, type AccessRequest } from "@/lib/admin";

const FILTERS = [
  { value: "pending", label: "Novos" },
  { value: "approved", label: "Aprovados" },
  { value: "rejected", label: "Recusados" },
  { value: "all", label: "Todos" },
] as const;

const EMPTY: Record<string, string> = {
  approved: "Nenhum pedido aprovado",
  rejected: "Nenhum pedido recusado",
  all: "Nenhum pedido ainda",
};

function Requests() {
  const params = useSearchParams();
  const raw = params.get("status");
  const filter = FILTERS.some((f) => f.value === raw) ? (raw as string) : "pending";
  const { toast } = useFeedback();
  const { summary } = useAdminSummary();

  const [rows, setRows] = useState<AccessRequest[] | null>(null);
  const [failed, setFailed] = useState(false);
  // Links recém-gerados: aparecem só aqui, enquanto a tela estiver aberta.
  const [reveals, setReveals] = useState<Record<number, Reveal>>({});
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await call<AccessRequest[]>(`/admin/access-requests?status=${filter}`));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [filter]);

  useEffect(() => {
    setRows(null);
    load();
  }, [load]);

  /** Roda a ação de uma linha: trava os botões, recarrega lista e contagem. */
  async function run(id: number, action: () => Promise<void>) {
    setBusy(id);
    try {
      await action();
    } catch (err) {
      toast((err as Error).message, "error");
    }
    await Promise.all([load(), refreshAdminSummary()]);
    setBusy(null);
  }

  const hide = (id: number) =>
    setReveals((prev) => {
      const { [id]: _gone, ...rest } = prev;
      return rest;
    });

  // Um pedido recém-aprovado sai do filtro "Novos", mas fica na tela enquanto o
  // bloco "Próximos passos" estiver aberto.
  const shown = rows
    ? [
        ...rows,
        ...Object.values(reveals)
          .map((v) => v.request)
          .filter((q) => !rows.some((r) => r.id === q.id)),
      ].sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id)
    : [];

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Filtro" className="flex flex-wrap gap-1">
        {FILTERS.map((f) => {
          const active = f.value === filter;
          return (
            <Link
              key={f.value}
              href={`/admin/solicitacoes?status=${f.value}`}
              role="tab"
              aria-selected={active}
              replace
              className={cx(
                "flex h-8 items-center rounded-control px-3 text-[13px] transition-colors duration-150",
                active ? "bg-raised font-medium text-fg" : "text-fg-2 hover:bg-raised/60 hover:text-fg",
              )}
            >
              {f.label}
            </Link>
          );
        })}
      </div>

      {rows === null ? (
        failed ? (
          <Note variant="warning">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span>Não foi possível carregar os pedidos</span>
              <Button variant="secondary" size="sm" onClick={load}>
                Tentar de novo
              </Button>
            </div>
          </Note>
        ) : (
          <Card padding="none">
            <SkeletonRows rows={3} avatar={false} />
          </Card>
        )
      ) : shown.length === 0 ? (
        <Card padding="none">
          <EmptyState
            icon={Inbox}
            title={filter === "pending" ? "Nenhum pedido novo" : EMPTY[filter]}
            description={
              filter === "pending" ? "Compartilhe o link /solicitar-acesso para receber pedidos" : undefined
            }
            action={
              filter === "pending" ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(
                        `${window.location.origin}/solicitar-acesso`,
                      );
                      toast("Link copiado");
                    } catch {
                      toast("Não foi possível copiar. Copie à mão: /solicitar-acesso", "error");
                    }
                  }}
                >
                  Copiar link
                </Button>
              ) : undefined
            }
          />
        </Card>
      ) : (
        <Card padding="none">
          <ul className="divide-y divide-line">
            {shown.map((r) => (
              <RequestRow
                key={r.id}
                request={r}
                busy={busy === r.id}
                reveal={reveals[r.id] ?? null}
                metaRolesUrl={summary?.meta_roles_url ?? null}
                onReveal={(token, request) =>
                  setReveals((prev) => ({ ...prev, [r.id]: { token, request } }))
                }
                onUpdated={(request) =>
                  setReveals((prev) => (prev[r.id] ? { ...prev, [r.id]: { ...prev[r.id], request } } : prev))
                }
                onHideReveal={() => hide(r.id)}
                run={(action) => run(r.id, action)}
              />
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

export default function AdminSolicitacoesPage() {
  return (
    <Suspense fallback={<SkeletonRows rows={3} avatar={false} />}>
      <Requests />
    </Suspense>
  );
}
