"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ShieldAlert } from "lucide-react";
import type { ReactNode } from "react";
import AppShell from "@/components/AppShell";
import LoadError from "@/components/LoadError";
import { Button, EmptyState, Skeleton, cx } from "@/components/ui";
import { retryUser, useUser } from "@/lib/user";

const TABS = [
  { href: "/admin", label: "Visão geral" },
  { href: "/admin/solicitacoes", label: "Solicitações" },
  { href: "/admin/pessoas", label: "Pessoas" },
];

/** Área só do dono. O backend responde 403 a quem não é admin; aqui é só a tela. */
export default function AdminLayout({ children }: { children: ReactNode }) {
  const { user, resolved, failed } = useUser();
  const pathname = usePathname();

  return (
    <AppShell title="Admin">
      {!resolved ? (
        <div aria-busy="true" aria-label="Carregando" className="space-y-4">
          <Skeleton className="h-8 w-72" />
          <Skeleton className="h-32 w-full" />
        </div>
      ) : failed && !user ? (
        <LoadError message="Não foi possível falar com o servidor" onRetry={() => void retryUser()} />
      ) : !user?.is_admin ? (
        <EmptyState
          icon={ShieldAlert}
          title="Esta área é só para administradores"
          action={
            <Button variant="secondary" href="/">
              Ir para o Início
            </Button>
          }
        />
      ) : (
        <div className="space-y-6">
          <nav aria-label="Administração" className="flex gap-1 border-b border-line">
            {TABS.map((t) => {
              const active = t.href === "/admin" ? pathname === "/admin" : pathname.startsWith(t.href);
              return (
                <Link
                  key={t.href}
                  href={t.href}
                  aria-current={active ? "page" : undefined}
                  className={cx(
                    "-mb-px border-b px-3 pb-2.5 pt-1 text-[13px] transition-colors duration-150",
                    active
                      ? "border-fg font-medium text-fg"
                      : "border-transparent text-fg-2 hover:text-fg",
                  )}
                >
                  {t.label}
                </Link>
              );
            })}
          </nav>
          {children}
        </div>
      )}
    </AppShell>
  );
}
