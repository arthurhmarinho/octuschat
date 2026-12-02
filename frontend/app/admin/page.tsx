"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, Card, Note, SkeletonRows } from "@/components/ui";
import { call, instagramUrl, useAdminSummary, type AccessRequest } from "@/lib/admin";
import { formatRelative } from "@/lib/format";

function Stat({ label, value, href }: { label: string; value: number; href: string }) {
  return (
    <Link href={href} className="group block">
      <Card className="flex h-full flex-col gap-3 transition-colors duration-150 group-hover:border-line-strong">
        <p className="min-h-10 text-[13px] text-fg-2">{label}</p>
        <p className="text-[28px] font-medium leading-none tabular-nums text-fg">{value}</p>
      </Card>
    </Link>
  );
}

export default function AdminOverviewPage() {
  const { summary, failed } = useAdminSummary();
  const [latest, setLatest] = useState<AccessRequest[] | null>(null);

  useEffect(() => {
    call<AccessRequest[]>("/admin/access-requests?status=pending")
      .then((rows) => setLatest(rows.slice(0, 5)))
      .catch(() => setLatest([]));
  }, []);

  return (
    <div className="space-y-6">
      {summary && summary.config_problems.length > 0 && (
        <Note variant="warning">
          {summary.config_problems.map((p) => (
            <p key={p}>Configuração do servidor com problema: {p}</p>
          ))}
        </Note>
      )}
      {summary?.requests_closed && (
        <Note variant="warning">
          Há pedidos demais esperando: o formulário de pedido de acesso está fechado até você
          decidir alguns
        </Note>
      )}
      {failed && !summary && <Note variant="warning">Não foi possível carregar os números</Note>}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Stat
          label="Pedidos novos"
          value={summary?.pending_requests ?? 0}
          href="/admin/solicitacoes?status=pending"
        />
        <Stat
          label="Aguardando você na Meta"
          value={summary?.approved_waiting_meta ?? 0}
          href="/admin/solicitacoes?status=approved"
        />
        <Stat
          label="Aguardando cadastro"
          value={summary?.waiting_signup ?? 0}
          href="/admin/solicitacoes?status=approved"
        />
        <Stat
          label="Pessoas sem Instagram"
          value={summary?.users_without_instagram ?? 0}
          href="/admin/pessoas"
        />
        <Stat
          label="Precisam reconectar"
          value={summary?.accounts_needing_reconnect ?? 0}
          href="/admin/pessoas"
        />
      </div>

      <Card padding="none">
        <div className="flex h-12 items-center justify-between border-b border-line px-5">
          <h2 className="text-[15px] font-medium text-fg">Últimos pedidos</h2>
          <Button variant="ghost" size="sm" href="/admin/solicitacoes?status=pending">
            Ver todos
          </Button>
        </div>
        {latest === null ? (
          <SkeletonRows rows={3} avatar={false} />
        ) : latest.length === 0 ? (
          <p className="px-5 py-8 text-sm text-fg-2">Nenhum pedido novo</p>
        ) : (
          <ul>
            {latest.map((r) => (
              <li
                key={r.id}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-line px-5 py-3 last:border-b-0"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-fg">{r.name}</p>
                  <p className="truncate text-[13px] text-fg-2">
                    {r.email} ·{" "}
                    <a
                      href={instagramUrl(r.ig_username)}
                      target="_blank"
                      rel="noreferrer"
                      className="underline"
                    >
                      @{r.ig_username}
                    </a>
                  </p>
                </div>
                <span className="text-xs text-fg-3">{formatRelative(r.created_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
