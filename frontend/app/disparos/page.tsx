"use client";

import { useState } from "react";
import { Send } from "lucide-react";
import AppShell from "@/components/AppShell";
import LoadError, { AccountsError } from "@/components/LoadError";
import { Button, Card, Field, Note, Textarea } from "@/components/ui";
import { revalidateAccounts, useAccount } from "@/lib/account";
import { getJson, useLoad } from "@/lib/useLoad";

export default function DisparosPage() {
  const { accountId, resolved, unavailable } = useAccount();
  const { data, failed, loading, retry } = useLoad<unknown[]>(accountId, () =>
    getJson(`/api/backend/contacts?account_id=${accountId}`),
  );
  // `null` = ainda não se sabe (carregando ou falhou).
  const count = !resolved || loading || unavailable || failed ? null : (data?.length ?? 0);
  const [text, setText] = useState("");

  return (
    <AppShell title="Disparos">
      <div className="max-w-2xl space-y-4">
        <p className="text-sm text-fg-2">Envie uma mensagem para vários contatos de uma vez</p>

        {unavailable && <AccountsError />}
        {failed && (
          <LoadError
            message="Não foi possível contar seus contatos. Verifique a conexão"
            onRetry={() => {
              revalidateAccounts();
              retry();
            }}
          />
        )}

        <Card className="space-y-4">
          <Field label="Mensagem" htmlFor="broadcast">
            <Textarea
              id="broadcast"
              rows={5}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Escreva o disparo"
            />
          </Field>

          <div className="flex items-center justify-between gap-4">
            <span className="font-mono text-xs text-fg-3">
              {count === null ? "—" : count} {count === 1 ? "contato" : "contatos"}
            </span>
            <div className="flex items-center gap-3">
              <span className="text-xs text-fg-3">Envio em massa ainda não está disponível</span>
              <Button variant="primary" icon={Send} disabled>
                Disparar
              </Button>
            </div>
          </div>
        </Card>

        <Note>Só recebem quem mandou mensagem nas últimas 24 horas</Note>
      </div>
    </AppShell>
  );
}
