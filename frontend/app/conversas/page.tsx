"use client";

import { Fragment, Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowUpRight, MessagesSquare } from "lucide-react";
import AppShell from "@/components/AppShell";
import Avatar from "@/components/Avatar";
import MessageBubble from "@/components/conversation/MessageBubble";
import { contactAvatarUrl } from "@/lib/avatar";
import { Card, EmptyState, IconButton, Note, Segmented, SkeletonRows, cx } from "@/components/ui";
import { useAccount } from "@/lib/account";
import { sourceLabel } from "@/lib/automation";
import { dayKey, formatDay, formatRelative, formatTime } from "@/lib/format";
import { previewText, tappedReply, toView, type Message } from "@/lib/messageView";

type Contact = {
  id: number;
  ig_user_id: string;
  username: string | null;
  has_avatar: boolean;
  avatar_pending: boolean;
  profile_synced_at: string | null;
  last_message_at: string | null;
  last_inbound_at: string | null;
};
type Conversation = {
  contact: Contact;
  messages: Message[];
};

const nameOf = (c: Contact) => (c.username ? `@${c.username}` : `usuário ${c.ig_user_id}`);

const DETAILS_KEY = "octus.conversas.detalhes";
const WINDOW_MS = 24 * 60 * 60 * 1000;

/** Janela da Meta: aberta por 24 h desde a última DM recebida do contato. */
function windowLabel(lastInboundAt: string | null): string {
  const until = lastInboundAt ? new Date(lastInboundAt).getTime() + WINDOW_MS : 0;
  return until > Date.now()
    ? `Janela de 24 h aberta até ${formatTime(until)}`
    : "Janela de 24 h fechada";
}

/** Escolha entre a visão do Instagram e a técnica, guardada neste navegador. */
function useDetails() {
  const [details, setDetails] = useState(false);
  useEffect(() => {
    try {
      setDetails(localStorage.getItem(DETAILS_KEY) === "1");
    } catch {
      // armazenamento bloqueado: fica na visão do Instagram
    }
  }, []);
  const choose = (next: boolean) => {
    setDetails(next);
    try {
      localStorage.setItem(DETAILS_KEY, next ? "1" : "0");
    } catch {
      // idem: vale só até recarregar
    }
  };
  return [details, choose] as const;
}

/**
 * Mensagens seguidas do mesmo lado, na mesma origem e a até 5 min, formam um
 * bloco: ficam juntas e, na visão do Instagram, só a última mostra a hora.
 */
const joins = (a: Message, b: Message) =>
  a.direction === b.direction &&
  a.source === b.source &&
  dayKey(a.created_at) === dayKey(b.created_at) &&
  Math.abs(+new Date(b.created_at) - +new Date(a.created_at)) <= 5 * 60000;

function Conversas() {
  const { accountId, resolved } = useAccount();
  const params = useSearchParams();
  const wanted = Number(params.get("c")) || null;
  const [convos, setConvos] = useState<Conversation[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  // Em telas estreitas só cabe uma coluna: lista ou conversa.
  const [mobileThread, setMobileThread] = useState(wanted != null);
  const [details, setDetails] = useDetails();
  const scroller = useRef<HTMLDivElement>(null);
  // Quem está no fim da conversa continua no fim quando uma imagem carrega.
  const atBottom = useRef(true);

  useEffect(() => {
    if (!resolved) return;
    if (!accountId) {
      setLoading(false);
      return;
    }
    fetch(`/api/backend/conversations?account_id=${accountId}`)
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((data: Conversation[]) => {
        setConvos(data);
        const target = data.find((c) => c.contact.id === wanted) ?? data[0];
        if (target) setSelected(target.contact.id);
      })
      .catch(() => setError(true))
      .finally(() => setLoading(false));
    // `wanted` só vale na abertura da página.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [accountId, resolved]);

  const current = convos.find((c) => c.contact.id === selected);

  // Abre sempre na mensagem mais recente.
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
    atBottom.current = true;
  }, [selected, loading]);

  if (loading) {
    return (
      <Card padding="none" className="overflow-hidden">
        <SkeletonRows rows={6} />
      </Card>
    );
  }
  if (error) {
    return (
      <Note variant="warning">
        Não foi possível carregar as conversas. Verifique a conexão e tente de novo
      </Note>
    );
  }
  if (convos.length === 0) {
    return (
      <Card padding="none">
        <EmptyState
          icon={MessagesSquare}
          title="Nenhuma conversa ainda"
          description="As mensagens trocadas com seus contatos aparecem aqui"
        />
      </Card>
    );
  }

  return (
    <Card padding="none" className="flex min-h-0 flex-1 overflow-hidden">
      {/* Lista */}
      <div
        className={cx(
          "w-full shrink-0 overflow-y-auto border-line md:block md:w-[300px] md:border-r",
          mobileThread && "hidden"
        )}
      >
        {convos.map((c) => {
          const last = c.messages[c.messages.length - 1];
          const active = c.contact.id === selected;
          return (
            <button
              key={c.contact.id}
              type="button"
              onClick={() => {
                setSelected(c.contact.id);
                setMobileThread(true);
              }}
              aria-current={active ? "true" : undefined}
              className={cx(
                "flex h-14 w-full items-center gap-3 border-b border-line px-4 text-left",
                "transition-colors duration-150 ease-out",
                active ? "bg-raised" : "hover:bg-raised/50"
              )}
            >
              <Avatar src={contactAvatarUrl(c.contact)} name={nameOf(c.contact)} size={32} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-fg">{nameOf(c.contact)}</p>
                <p className="truncate text-[13px] text-fg-2">
                  {last ? (last.direction === "out" ? "Você: " : "") + previewText(toView(last)) : ""}
                </p>
              </div>
              {last && (
                <span className="shrink-0 font-mono text-xs text-fg-3">
                  {formatRelative(last.created_at)}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Thread */}
      <div className={cx("min-w-0 flex-1 flex-col md:flex", mobileThread ? "flex" : "hidden")}>
        {current ? (
          <>
            <div className="flex min-h-14 shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-line px-3 py-2 md:flex-nowrap md:px-5">
              <IconButton
                icon={ArrowLeft}
                aria-label="Voltar para as conversas"
                onClick={() => setMobileThread(false)}
                className="md:hidden"
              />
              {/* `key`: sem ela a foto do contato anterior fica até a nova carregar. */}
              <Avatar
                key={current.contact.id}
                src={contactAvatarUrl(current.contact)}
                name={nameOf(current.contact)}
                size={32}
              />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-fg">{nameOf(current.contact)}</p>
                <div className="flex flex-wrap items-center gap-x-3 text-xs text-fg-3">
                  {current.contact.username && (
                    <a
                      href={`https://instagram.com/${encodeURIComponent(current.contact.username)}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-0.5 text-fg-2 transition-colors duration-150 ease-out hover:text-fg"
                    >
                      Abrir no Instagram
                      <ArrowUpRight size={12} strokeWidth={1.5} />
                    </a>
                  )}
                  <span>{windowLabel(current.contact.last_inbound_at)}</span>
                  {details && <span className="font-mono">IGSID {current.contact.ig_user_id}</span>}
                </div>
              </div>
              <div className="w-full shrink-0 md:w-[190px]">
                <Segmented
                  aria-label="Modo de exibição da conversa"
                  value={details ? "detalhes" : "instagram"}
                  onChange={(v) => setDetails(v === "detalhes")}
                  options={[
                    { value: "instagram", label: "Instagram" },
                    { value: "detalhes", label: "Detalhes" },
                  ]}
                />
              </div>
            </div>
            <div
              ref={scroller}
              onScroll={(e) => {
                const el = e.currentTarget;
                atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
              }}
              onLoadCapture={(e) => {
                if (atBottom.current) e.currentTarget.scrollTop = e.currentTarget.scrollHeight;
              }}
              className="flex-1 overflow-y-auto p-5"
            >
              {current.messages.map((m, i) => {
                const out = m.direction === "out";
                const prev = current.messages[i - 1];
                const next = current.messages[i + 1];
                const newDay = !prev || dayKey(prev.created_at) !== dayKey(m.created_at);
                const joinsPrev = !newDay && !!prev && joins(prev, m);
                const lastOfBlock = !next || !joins(m, next);
                return (
                  <Fragment key={m.id}>
                    {newDay && (
                      <div className={cx("flex justify-center", i > 0 && "mt-6", "mb-4")}>
                        <span className="rounded-full bg-raised px-3 py-1 text-xs text-fg-3">
                          {formatDay(m.created_at)}
                        </span>
                      </div>
                    )}
                    <div className={cx(!newDay && (joinsPrev && !details ? "mt-1" : "mt-4"))}>
                      <MessageBubble
                        view={toView(m)}
                        out={out}
                        details={details}
                        tappedReply={tappedReply(current.messages, i)}
                        showAvatar={!out && lastOfBlock}
                        avatar={{ src: contactAvatarUrl(current.contact), name: nameOf(current.contact) }}
                        meta={
                          details || lastOfBlock
                            ? `${formatTime(m.created_at)} · via ${sourceLabel(m.source)}`
                            : undefined
                        }
                      />
                    </div>
                  </Fragment>
                );
              })}
            </div>
          </>
        ) : (
          <div className="flex flex-1 items-center justify-center text-sm text-fg-3">
            Selecione uma conversa
          </div>
        )}
      </div>
    </Card>
  );
}

export default function ConversasPage() {
  return (
    <AppShell title="Conversas" fill>
      <Suspense fallback={null}>
        <Conversas />
      </Suspense>
    </AppShell>
  );
}
