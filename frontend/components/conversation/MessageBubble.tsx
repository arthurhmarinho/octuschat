"use client";

import { useState } from "react";
import Avatar from "@/components/Avatar";
import { Note, cx } from "@/components/ui";
import { FALLBACK_TEXT, kindLabel, type MessageButton, type MessageView } from "@/lib/messageView";

type Props = {
  view: MessageView;
  out: boolean;
  /** Visão técnica: URL dos botões, tipo da mensagem e aviso de fallback. */
  details: boolean;
  /** Título do chip que o contato tocou. */
  tappedReply: string | null;
  /** Último balão de um bloco recebido: a foto fica ao lado dele. */
  showAvatar: boolean;
  avatar: { src: string | null; name: string };
  /** "14:32 · via DM"; ausente quando o bloco mostra a hora mais abaixo. */
  meta?: string;
};

/** Uma mensagem com a estrutura que ela tem no Instagram, nas cores do painel. */
export default function MessageBubble({
  view,
  out,
  details,
  tappedReply,
  showAvatar,
  avatar,
  meta,
}: Props) {
  const shape = cx("rounded-panel", out ? "rounded-br-sm" : "rounded-bl-sm");
  const skin = out ? "bg-fg text-on-fg" : "bg-raised text-fg";
  // Recuo do que fica sob um balão recebido: a coluna da foto (24) + o vão (8).
  const under = !out && "pl-8";
  const side = out ? "justify-end" : "justify-start";

  return (
    <div className={cx("flex", side)}>
      <div className={cx("flex min-w-0 max-w-[85%] flex-col md:max-w-[70%]", out ? "items-end" : "items-start")}>
        <div className="flex max-w-full items-end gap-2">
          {!out && (
            <span className="flex w-6 shrink-0">
              {showAvatar && <Avatar src={avatar.src} name={avatar.name} size={24} />}
            </span>
          )}
          <div className="min-w-0">
            {view.kind === "image" ? (
              <Picture url={view.url} shape={shape} />
            ) : view.kind === "buttons" ? (
              <div className={cx("overflow-hidden text-sm", shape, skin)}>
                {view.text && (
                  <p className="whitespace-pre-wrap break-words px-4 py-2.5">{view.text}</p>
                )}
                {view.buttons.map((b, i) => (
                  <ButtonRow
                    key={i}
                    button={b}
                    out={out}
                    details={details}
                    divided={i > 0 || !!view.text}
                  />
                ))}
              </div>
            ) : (
              <div
                className={cx(
                  "whitespace-pre-wrap break-words px-4 py-2.5 text-sm",
                  shape,
                  skin,
                  view.kind === "story_mention" && "!text-fg-2"
                )}
              >
                {view.text}
              </div>
            )}
          </div>
        </div>

        {view.kind === "quick_replies" && (
          <div className={cx("mt-1.5 flex flex-wrap gap-1.5", side, under)}>
            {view.replies.map((r, i) => {
              const tapped = r.title === tappedReply;
              return (
                <span
                  key={i}
                  title={tapped ? "Tocada pelo contato" : undefined}
                  className={cx(
                    "rounded-full border border-line px-3 py-1 text-[13px]",
                    tapped ? "bg-raised text-fg" : "text-fg-2"
                  )}
                >
                  {r.title}
                </span>
              );
            })}
          </div>
        )}

        {details && (
          <div className={cx("mt-1 flex max-w-full flex-col gap-1.5", out ? "items-end" : "items-start", under)}>
            {view.kind === "image" && <Url url={view.url} link className="text-fg-3" />}
            <span className="text-xs text-fg-3">{kindLabel(view)}</span>
            {view.kind === "text" && view.fallback && (
              <Note variant="warning">{FALLBACK_TEXT[view.fallback]}</Note>
            )}
          </div>
        )}

        {meta && <span className={cx("mt-1 block font-mono text-xs text-fg-3", under)}>{meta}</span>}
      </div>
    </div>
  );
}

function ButtonRow({
  button,
  out,
  details,
  divided,
}: {
  button: MessageButton;
  out: boolean;
  details: boolean;
  divided: boolean;
}) {
  return (
    <a
      href={button.url}
      target="_blank"
      rel="noopener noreferrer"
      className={cx(
        "block px-4 py-2.5 text-center transition-colors duration-150 ease-out",
        divided && "border-t",
        out ? "border-on-fg/15 hover:bg-on-fg/5" : "border-line hover:bg-fg/5"
      )}
    >
      <span className="block break-words font-medium">{button.label}</span>
      {details && <Url url={button.url} className={out ? "text-on-fg/60" : "text-fg-3"} />}
    </a>
  );
}

/**
 * URL sem o `https://`, cortada, completa no `title`. Não empurra a largura do
 * balão (`w-0 min-w-full`): ocupa o que o texto e os rótulos deixarem, com um
 * mínimo legível. `link` quando não está dentro de um link.
 */
function Url({ url, link, className }: { url: string; link?: boolean; className: string }) {
  const cls = cx("block w-0 min-w-full truncate font-mono text-xs", className);
  const short = url.replace(/^https?:\/\//, "");
  return (
    <span className="block w-64 max-w-full">
      {link ? (
        <a href={url} target="_blank" rel="noopener noreferrer" title={url} className={cx(cls, "hover:text-fg")}>
          {short}
        </a>
      ) : (
        <span title={url} className={cls}>
          {short}
        </span>
      )}
    </span>
  );
}

function Picture({ url, shape }: { url: string; shape: string }) {
  const [broken, setBroken] = useState(false);
  if (broken) {
    return (
      <div
        className={cx(
          "flex h-28 w-48 items-center justify-center border border-line bg-raised px-3 text-center text-xs text-fg-3",
          shape
        )}
      >
        Não foi possível carregar a imagem
      </div>
    );
  }
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={url}
      alt="Imagem enviada"
      onError={() => setBroken(true)}
      className={cx("max-h-64 max-w-full border border-line object-contain", shape)}
    />
  );
}
