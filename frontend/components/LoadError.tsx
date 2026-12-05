"use client";

import { Button, Note } from "@/components/ui";
import { retryAccounts } from "@/lib/account";

/** Uma busca falhou: o carregamento acaba aqui, com como refazê-la. */
export default function LoadError({
  message,
  onRetry,
  className,
}: {
  message: string;
  onRetry: () => void;
  className?: string;
}) {
  return (
    <Note variant="warning" className={className}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span>{message}</span>
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Tentar de novo
        </Button>
      </div>
    </Note>
  );
}

/** A lista de contas não veio e não há cache: sem ela a tela não tem o que pedir. */
export function AccountsError({ className }: { className?: string }) {
  return (
    <LoadError
      message="Não foi possível falar com o servidor. Tente de novo em alguns segundos"
      onRetry={() => void retryAccounts()}
      className={className}
    />
  );
}
