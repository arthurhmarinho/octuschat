"use client";

import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import LoadError from "@/components/LoadError";
import { Card, Skeleton } from "@/components/ui";
import AutomationForm, { type AutomationInitial } from "@/components/AutomationForm";
import { getJson, useLoad } from "@/lib/useLoad";
import type { Trigger } from "@/lib/automation";
import type { FlowGraph } from "@/lib/flowGraph";

type Saved = {
  name: string | null;
  trigger: Trigger;
  keyword: string | null;
  exclude_keywords: string | null;
  post_id: string | null;
  bind_next: boolean;
  public_reply: string | null;
  graph: FlowGraph | null;
};

async function loadAutomation(id: number): Promise<AutomationInitial> {
  const a = await getJson<Saved>(`/api/backend/automations/${id}`);
  return {
    name: a.name ?? "",
    trigger: a.trigger,
    keyword: a.keyword ?? "",
    excludeKeywords: a.exclude_keywords ?? "",
    postId: a.post_id ?? "",
    scope: a.post_id ? "specific" : a.bind_next ? "next" : "all",
    publicReply: a.public_reply ?? "",
    graph: a.graph ?? null,
  };
}

export default function EditAutomationPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const { data: initial, failed: error, retry } = useLoad(id, () => loadAutomation(id));

  if (error) {
    return (
      <AppShell title="Editar automação">
        <LoadError
          message="Não foi possível carregar esta automação. Verifique a conexão"
          onRetry={retry}
        />
      </AppShell>
    );
  }

  if (!initial) {
    return (
      <AppShell title="Editar automação">
        <div aria-busy="true" aria-label="Carregando" className="grid gap-8 lg:grid-cols-[1fr_320px]">
          <div className="space-y-8">
            <Skeleton className="h-5 w-32" />
            <Card className="space-y-5">
              {[0, 1, 2].map((i) => (
                <div key={i} className="space-y-2">
                  <Skeleton className="h-3.5 w-20" />
                  <Skeleton className="h-9 w-full" />
                </div>
              ))}
            </Card>
          </div>
          <Skeleton className="hidden h-[420px] rounded-panel lg:block" />
        </div>
      </AppShell>
    );
  }

  // `key`: o formulário só lê `initial` ao montar.
  return <AutomationForm key={id} automationId={id} initial={initial} />;
}
