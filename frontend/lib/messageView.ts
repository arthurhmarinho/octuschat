/**
 * Como uma mensagem gravada deve ser desenhada na conversa.
 *
 * Mensagens novas trazem `payload` (a estrutura que saiu para o Instagram).
 * As antigas só têm o `text` achatado pelo backend, que é interpretado aqui.
 *
 * Sem dependências: `scripts/check-message-view.mjs` importa este arquivo.
 */

export type MessageButton = { label: string; url: string };
export type MessageReply = { title: string };
export type Fallback = "buttons_as_text" | "quick_replies_dropped";

type TextPayload = {
  kind: "text";
  text: string;
  fallback?: Fallback;
  /** Só no fallback: o que a automação tentou mandar. */
  buttons?: MessageButton[];
  replies?: MessageReply[];
};

type SharedPayload =
  | TextPayload
  | { kind: "buttons"; text: string; buttons: MessageButton[] }
  | { kind: "quick_replies"; text: string; replies: MessageReply[] }
  | { kind: "image"; url: string };

export type MessagePayload = SharedPayload | { kind: "story_mention" };

export type MessageView = SharedPayload | { kind: "story_mention"; text: string };

export type Message = {
  id: number;
  direction: "in" | "out";
  text: string;
  source: string;
  created_at: string;
  payload?: MessagePayload | null;
};

const IMAGE = /^\[imagem\] (https?:\/\/\S+)$/;
const BUTTON = /^\[(.+?)\] → (https?:\/\/\S+)$/;
const REPLIES = /^\[[^[\]]+\](?: \[[^[\]]+\])*$/;
const EMBEDDED = /^👉 .+: https?:\/\/\S+$/;

/** Índice da 1ª linha do bloco final em que todas casam com `re`. */
function tailStart(lines: string[], re: RegExp): number {
  let start = lines.length;
  while (start > 0 && re.test(lines[start - 1])) start--;
  return start;
}

/** Mensagem enviada antes do `payload`: lê a estrutura do fim para o começo. */
function parseLegacy(text: string): MessageView {
  const image = IMAGE.exec(text);
  if (image) return { kind: "image", url: image[1] };

  const lines = text.split("\n");
  const n = lines.length;

  // "texto\n\n[rótulo] → url"
  const buttons = tailStart(lines, BUTTON);
  if (buttons < n && buttons > 0 && lines[buttons - 1] === "") {
    return {
      kind: "buttons",
      text: lines.slice(0, buttons - 1).join("\n"),
      buttons: lines.slice(buttons).map((line) => {
        const [, label, url] = BUTTON.exec(line)!;
        return { label, url };
      }),
    };
  }

  // "texto\n\n[a] [b]"
  if (n >= 2 && lines[n - 2] === "" && REPLIES.test(lines[n - 1])) {
    return {
      kind: "quick_replies",
      text: lines.slice(0, n - 2).join("\n"),
      replies: lines[n - 1]
        .slice(1, -1)
        .split("] [")
        .map((title) => ({ title })),
    };
  }

  // "texto\n\n👉 rótulo: url": os botões saíram como texto. Fica como saiu.
  const embedded = tailStart(lines, EMBEDDED);
  if (embedded < n && (embedded === 0 || lines[embedded - 1] === "")) {
    return { kind: "text", text, fallback: "buttons_as_text" };
  }

  return { kind: "text", text };
}

export function toView(m: Pick<Message, "direction" | "text" | "payload">): MessageView {
  if (m.payload) {
    return m.payload.kind === "story_mention" ? { kind: "story_mention", text: m.text } : m.payload;
  }
  return m.direction === "out" ? parseLegacy(m.text) : { kind: "text", text: m.text };
}

/** Uma linha para as listas: o texto sem os botões; imagem vira "Imagem". */
export function previewText(view: MessageView): string {
  if (view.kind === "image") return "Imagem";
  if (view.kind === "buttons" && !view.text) return view.buttons.map((b) => b.label).join(", ");
  return view.text;
}

export function kindLabel(view: MessageView): string {
  switch (view.kind) {
    case "buttons":
      return "Botões (template)";
    case "quick_replies":
      return "Respostas rápidas";
    case "image":
      return "Imagem";
    case "story_mention":
      return "Menção em story";
    default:
      return "Texto";
  }
}

export const FALLBACK_TEXT: Record<Fallback, string> = {
  buttons_as_text: "A Meta recusou os botões; saiu como texto com os links",
  quick_replies_dropped: "A Meta recusou as respostas rápidas; saiu só o texto",
};

/** Chip que o contato tocou: o que a próxima mensagem recebida repete. */
export function tappedReply(messages: Message[], index: number): string | null {
  const view = toView(messages[index]);
  if (view.kind !== "quick_replies") return null;
  const next = messages.slice(index + 1).find((m) => m.direction === "in");
  if (!next) return null;
  const said = next.text.trim().toLocaleLowerCase("pt-BR");
  return view.replies.find((r) => r.title.trim().toLocaleLowerCase("pt-BR") === said)?.title ?? null;
}
