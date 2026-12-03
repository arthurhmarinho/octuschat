// Casos de `lib/messageView.ts`. Rodar de `frontend/`: node scripts/check-message-view.mjs
// (precisa de um Node que importe .ts direto: 22.18 ou mais novo).
import assert from "node:assert/strict";
import { previewText, tappedReply, toView } from "../lib/messageView.ts";

const out = (text, payload) => ({ direction: "out", text, payload });
const URL_A = "https://exemplo.com/acesso?ref=ig";
const URL_B = "https://exemplo.com/duvidas";

let total = 0;
function check(name, fn) {
  total++;
  try {
    fn();
  } catch (err) {
    console.error(`falhou: ${name}`);
    throw err;
  }
}

check("um botão, formato do print", () => {
  const view = toView(out(`Boa pergunta! 🔒 Nada de senha.\n\n[Pedir acesso] → ${URL_A}`));
  assert.deepEqual(view, {
    kind: "buttons",
    text: "Boa pergunta! 🔒 Nada de senha.",
    buttons: [{ label: "Pedir acesso", url: URL_A }],
  });
  assert.equal(previewText(view), "Boa pergunta! 🔒 Nada de senha.");
});

check("vários botões e texto com parágrafos", () => {
  const view = toView(out(`Oi!\n\nEscolha:\n\n[Pedir acesso] → ${URL_A}\n[Dúvidas] → ${URL_B}`));
  assert.equal(view.kind, "buttons");
  assert.equal(view.text, "Oi!\n\nEscolha:");
  assert.deepEqual(view.buttons.map((b) => b.url), [URL_A, URL_B]);
});

check("só botões, sem texto", () => {
  const view = toView(out(`\n\n[Pedir acesso] → ${URL_A}`));
  assert.equal(view.kind, "buttons");
  assert.equal(view.text, "");
  assert.equal(previewText(view), "Pedir acesso");
});

check("linha de botão sem a linha em branco é texto", () => {
  assert.equal(toView(out(`veja\n[Pedir acesso] → ${URL_A}`)).kind, "text");
});

check("imagem", () => {
  const view = toView(out("[imagem] https://exemplo.com/f.jpg"));
  assert.deepEqual(view, { kind: "image", url: "https://exemplo.com/f.jpg" });
  assert.equal(previewText(view), "Imagem");
  assert.equal(toView(out("olha [imagem] https://exemplo.com/f.jpg")).kind, "text");
});

check("respostas rápidas", () => {
  assert.deepEqual(toView(out("Quer o link?\n\n[Quero] [Agora não]")), {
    kind: "quick_replies",
    text: "Quer o link?",
    replies: [{ title: "Quero" }, { title: "Agora não" }],
  });
  assert.equal(toView(out("Quer?\n\n[Sim]")).kind, "quick_replies");
  assert.equal(toView(out("[Sim] [Não]")).kind, "text");
  assert.equal(toView(out("Quer?\n\n[Sim] ou não")).kind, "text");
});

check("botões embutidos no texto: fallback, texto como saiu", () => {
  const text = `Boa pergunta!\n\n👉 Pedir acesso: ${URL_A}\n👉 Dúvidas: ${URL_B}`;
  assert.deepEqual(toView(out(text)), { kind: "text", text, fallback: "buttons_as_text" });
  assert.equal(toView(out(`👉 Pedir acesso: ${URL_A}`)).fallback, "buttons_as_text");
  assert.equal(toView(out("👉 olha isto: sem link")).fallback, undefined);
});

check("texto puro", () => {
  assert.deepEqual(toView(out("Tem risco?")), { kind: "text", text: "Tem risco?" });
});

check("recebida não é interpretada", () => {
  const text = `x\n\n[Pedir acesso] → ${URL_A}`;
  assert.deepEqual(toView({ direction: "in", text }), { kind: "text", text });
});

check("payload é repassado", () => {
  const payload = { kind: "buttons", text: "Oi", buttons: [{ label: "A", url: URL_A }] };
  assert.equal(toView(out("qualquer", payload)), payload);
  assert.deepEqual(
    toView({ direction: "in", text: "Mencionou você em um story", payload: { kind: "story_mention" } }),
    { kind: "story_mention", text: "Mencionou você em um story" },
  );
});

check("chip tocado", () => {
  const thread = [
    out("Quer?\n\n[Quero] [Agora não]"),
    out("..."),
    { direction: "in", text: " agora NÃO " },
    { direction: "in", text: "Quero" },
  ];
  assert.equal(tappedReply(thread, 0), "Agora não");
  assert.equal(tappedReply(thread, 1), null);
  assert.equal(tappedReply(thread.slice(0, 2), 0), null);
});

console.log(`messageView: ${total} casos ok`);
