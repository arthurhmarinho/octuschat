"use client";

import Link from "next/link";
import { useState } from "react";
import { Ellipsis } from "lucide-react";
import { Button, IconButton, Input, StatusDot, Textarea, useFeedback } from "@/components/ui";
import {
  call,
  instagramUrl,
  inviteMessage,
  mailtoHref,
  rolesUrl,
  signupUrl,
  type AccessRequest,
  type AccessRequestWithToken,
  type Stage,
} from "@/lib/admin";
import { formatRelative } from "@/lib/format";

/** O link recém-gerado de um pedido. Some ao fechar o bloco ou sair da tela. */
export type Reveal = { token: string; request: AccessRequest };

const TONE: Record<Stage, "positive" | "neutral" | "negative"> = {
  pending: "neutral",
  rejected: "neutral",
  approved_link: "neutral",
  approved_meta: "neutral",
  signed_up: "neutral",
  active: "positive",
  invite_expired: "negative",
};

const NOTE_MAX = 500;

function daysLeft(iso: string | null): number {
  if (!iso) return 0;
  return Math.max(1, Math.ceil((new Date(iso).getTime() - Date.now()) / 86400000));
}

function stageLabel(r: AccessRequest): string {
  switch (r.stage) {
    case "pending":
      return "Novo";
    case "rejected":
      return "Recusado";
    case "approved_link":
      return "Aprovado · falta adicionar na Meta";
    case "approved_meta": {
      const d = daysLeft(r.invite_expires_at);
      return `Aguardando a pessoa criar a conta (vence em ${d} ${d === 1 ? "dia" : "dias"})`;
    }
    case "signed_up":
      return "Conta criada · falta conectar o Instagram";
    case "active":
      return r.instagram_connected ? `Ativo · @${r.instagram_connected}` : "Ativo";
    case "invite_expired":
      return "Convite venceu";
  }
}

export default function RequestRow({
  request: r,
  busy,
  reveal,
  metaRolesUrl,
  onReveal,
  onUpdated,
  onHideReveal,
  run,
}: {
  request: AccessRequest;
  busy: boolean;
  reveal: Reveal | null;
  metaRolesUrl: string | null;
  onReveal: (token: string, request: AccessRequest) => void;
  onUpdated: (request: AccessRequest) => void;
  onHideReveal: () => void;
  run: (action: () => Promise<void>) => Promise<void>;
}) {
  const { toast } = useFeedback();
  const [expanded, setExpanded] = useState(false);
  const [menu, setMenu] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [rejectNote, setRejectNote] = useState("");
  const [editingNote, setEditingNote] = useState(false);
  const [noteDraft, setNoteDraft] = useState("");
  const [deleting, setDeleting] = useState(false);

  const base = `/admin/access-requests/${r.id}`;
  const message = r.message ?? "";
  const longMessage = message.length > 120;

  async function copy(text: string, done: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast(done);
    } catch {
      toast("Não foi possível copiar. Selecione o texto e copie à mão", "error");
    }
  }

  const approve = () =>
    run(async () => {
      const out = await call<AccessRequestWithToken>(`${base}/approve`, "POST");
      onReveal(out.token, out.request);
    });

  const renew = () =>
    run(async () => {
      const out = await call<AccessRequestWithToken>(`${base}/renew-link`, "POST");
      onReveal(out.token, out.request);
    });

  const markMeta = () =>
    run(async () => {
      onUpdated(await call<AccessRequest>(`${base}/meta-added`, "POST"));
    });

  const reject = () =>
    run(async () => {
      await call(`${base}/reject`, "POST", { note: rejectNote.trim() || null });
      setRejecting(false);
      setRejectNote("");
    });

  const reopen = () =>
    run(async () => {
      await call(`${base}/reopen`, "POST");
    });

  const saveNote = () =>
    run(async () => {
      onUpdated(await call<AccessRequest>(base, "PATCH", { admin_note: noteDraft.trim() || null }));
      setEditingNote(false);
    });

  const remove = () =>
    run(async () => {
      await call(base, "DELETE");
      onHideReveal();
    });

  const link = reveal ? signupUrl(reveal.token) : "";
  const text = reveal ? inviteMessage(r, link) : "";

  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1">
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
      </div>

      <p className="mt-2 flex items-center gap-2 text-[13px] text-fg-2">
        <StatusDot tone={TONE[r.stage]} />
        {stageLabel(r)}
      </p>

      {message && (
        <p className="mt-2 break-words text-[13px] text-fg-3">
          {expanded || !longMessage ? message : `${message.slice(0, 120)}…`}
          {longMessage && (
            <button
              type="button"
              onClick={() => setExpanded((v) => !v)}
              className="ml-1 text-fg-2 underline hover:text-fg"
            >
              {expanded ? "ver menos" : "ver mais"}
            </button>
          )}
        </p>
      )}

      {r.admin_note && !editingNote && (
        <p className="mt-2 break-words text-[13px] text-fg-3">Nota interna: {r.admin_note}</p>
      )}

      {reveal && (
        <div className="mt-3 rounded-control border border-line-strong p-3">
          <p className="text-[13px] font-medium text-fg">Próximos passos</p>
          <p className="mt-1 text-xs text-fg-3">
            O link de cadastro aparece só agora. Vale por 7 dias e serve uma vez
          </p>

          <p className="mt-3 text-[13px] font-medium text-fg-2">1. Adicione o testador na Meta</p>
          <p className="mt-1 text-[13px] text-fg-2">
            Adicione <span className="font-medium text-fg">@{r.ig_username}</span> como Testador do
            Instagram em{" "}
            <a
              href={rolesUrl(metaRolesUrl)}
              target="_blank"
              rel="noreferrer"
              className="text-fg underline"
            >
              Funções do app na Meta
            </a>
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => copy(r.ig_username, "@ copiado")}
            >
              Copiar @
            </Button>
            {r.meta_tester_added ? (
              <span className="flex h-8 items-center text-[13px] text-fg-2">Marcado na Meta</span>
            ) : (
              <Button variant="secondary" size="sm" disabled={busy} onClick={markMeta}>
                Já adicionei na Meta
              </Button>
            )}
          </div>

          <p className="mt-4 text-[13px] font-medium text-fg-2">2. Envie o link de cadastro</p>
          <Input
            readOnly
            value={link}
            aria-label="Link de cadastro"
            onFocus={(e) => e.target.select()}
            className="mt-2 font-mono text-xs"
          />
          <div className="mt-2 flex flex-wrap gap-2">
            <a
              href={mailtoHref(r.email, text)}
              className="inline-flex h-8 items-center justify-center rounded-control border border-line bg-raised px-3 text-[13px] font-medium text-fg transition-[border-color] duration-150 hover:border-line-strong"
            >
              Enviar por e-mail
            </a>
            <Button variant="secondary" size="sm" onClick={() => copy(text, "Mensagem copiada")}>
              Copiar mensagem
            </Button>
            <Button variant="secondary" size="sm" onClick={() => copy(link, "Link copiado")}>
              Copiar link
            </Button>
          </div>
          <div className="mt-3">
            <Button variant="ghost" size="sm" onClick={onHideReveal} className="-ml-3">
              Fechar
            </Button>
          </div>
        </div>
      )}

      {/* Ações do estágio */}
      {!reveal && !rejecting && !editingNote && !deleting && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {r.stage === "pending" && (
            <>
              <Button variant="primary" size="sm" disabled={busy} onClick={approve}>
                Aprovar
              </Button>
              <Button variant="secondary" size="sm" disabled={busy} onClick={() => setRejecting(true)}>
                Recusar
              </Button>
            </>
          )}
          {r.stage === "approved_link" && (
            <>
              <Button variant="secondary" size="sm" disabled={busy} onClick={markMeta}>
                Já adicionei na Meta
              </Button>
              <Button variant="ghost" size="sm" disabled={busy} onClick={renew}>
                Gerar novo link
              </Button>
            </>
          )}
          {(r.stage === "approved_meta" || r.stage === "invite_expired") && (
            <Button variant="secondary" size="sm" disabled={busy} onClick={renew}>
              Gerar novo link
            </Button>
          )}
          {(r.stage === "signed_up" || r.stage === "active") && (
            <Link href="/admin/pessoas" className="text-[13px] text-fg-2 underline hover:text-fg">
              Ver em Pessoas
            </Link>
          )}
          {r.stage === "rejected" && (
            <Button variant="secondary" size="sm" disabled={busy} onClick={reopen}>
              Reabrir
            </Button>
          )}
          <IconButton
            icon={Ellipsis}
            aria-label="Mais ações"
            aria-expanded={menu}
            onClick={() => setMenu((v) => !v)}
          />
          {menu && (
            <>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setNoteDraft(r.admin_note ?? "");
                  setEditingNote(true);
                  setMenu(false);
                }}
              >
                Nota interna
              </Button>
              <Button
                variant="danger"
                size="sm"
                onClick={() => {
                  setDeleting(true);
                  setMenu(false);
                }}
              >
                Excluir pedido
              </Button>
            </>
          )}
        </div>
      )}

      {rejecting && (
        <div className="mt-3 max-w-md space-y-2">
          <Textarea
            aria-label="Nota interna (opcional)"
            placeholder="Nota interna (opcional). Quem pediu não vê"
            maxLength={NOTE_MAX}
            value={rejectNote}
            onChange={(e) => setRejectNote(e.target.value)}
            autoFocus
          />
          <div className="flex gap-2">
            <Button variant="danger" size="sm" disabled={busy} onClick={reject}>
              Recusar pedido
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setRejecting(false)}>
              Voltar
            </Button>
          </div>
        </div>
      )}

      {editingNote && (
        <div className="mt-3 max-w-md space-y-2">
          <Textarea
            aria-label="Nota interna"
            placeholder="Nota interna. Quem pediu não vê"
            maxLength={NOTE_MAX}
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            autoFocus
          />
          <div className="flex gap-2">
            <Button variant="primary" size="sm" disabled={busy} onClick={saveNote}>
              Salvar nota
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setEditingNote(false)}>
              Cancelar
            </Button>
          </div>
        </div>
      )}

      {deleting && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-[13px] text-fg-2">Excluir definitivamente?</span>
          <Button variant="danger" size="sm" disabled={busy} onClick={remove}>
            Excluir
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setDeleting(false)}>
            Manter
          </Button>
        </div>
      )}
    </li>
  );
}
