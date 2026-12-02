"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { Button, Card, Field, Input, Textarea } from "@/components/ui";

const MESSAGE_MAX = 500;
const IG_RE = /^[a-z0-9._]{1,30}$/;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/** Aceita com ou sem "@", em qualquer caixa. */
const normalizeIg = (v: string) => v.trim().replace(/^@/, "").toLowerCase();

export default function SolicitarAcessoPage() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [ig, setIg] = useState("");
  const [message, setMessage] = useState("");
  // Honeypot: invisível para gente, preenchido por robôs.
  const [website, setWebsite] = useState("");
  const [errors, setErrors] = useState<{ email?: string; ig?: string }>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [sent, setSent] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const igClean = normalizeIg(ig);
    const found: { email?: string; ig?: string } = {};
    if (!EMAIL_RE.test(email.trim())) found.email = "E-mail inválido";
    if (!IG_RE.test(igClean)) {
      found.ig = "Use letras, números, ponto e sublinhado (até 30)";
    }
    setErrors(found);
    setError(null);
    if (found.email || found.ig) return;

    setLoading(true);
    try {
      const res = await fetch("/api/auth/access-request", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: name.trim(),
          email: email.trim(),
          ig_username: igClean,
          message: message.trim(),
          website,
        }),
      });
      if (res.ok) {
        setSent(true);
        return;
      }
      const data = await res.json().catch(() => ({}));
      setError(data.detail || "Não foi possível enviar. Tente de novo");
    } catch {
      setError("Não foi possível enviar. Verifique a conexão");
    }
    setLoading(false);
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-bg px-4 py-8">
      <Card padding="none" className="w-full max-w-[360px] rounded-panel p-6">
        {sent ? (
          <div>
            <h1 className="text-base font-medium text-fg">Pedido enviado</h1>
            <p className="mt-3 text-[13px] leading-5 text-fg-2">
              Quando for aprovado, você recebe o link para criar sua conta no e-mail
              informado. Fique de olho também nos convites de testador em Instagram →
              Configurações → Apps e sites.
            </p>
            <p className="mt-3 text-[13px] leading-5 text-fg-2">
              <a
                href="https://www.instagram.com/accounts/manage_access/"
                target="_blank"
                rel="noopener noreferrer"
                className="underline hover:text-fg"
              >
                Abrir Apps e sites no Instagram
              </a>
            </p>
            <Button variant="secondary" href="/entrar" className="mt-5 w-full">
              Voltar para o login
            </Button>
          </div>
        ) : (
          <form onSubmit={onSubmit} noValidate>
            <h1 className="text-base font-medium text-fg">Pedir acesso</h1>
            <p className="mb-6 mt-1 text-[13px] text-fg-2">
              O Octus Chat está em fase de testes. Conte quem você é e liberamos seu acesso
            </p>

            <div className="space-y-4">
              <Field label="Nome" htmlFor="name">
                <Input
                  id="name"
                  autoComplete="name"
                  autoFocus
                  required
                  maxLength={120}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </Field>

              <Field label="E-mail" htmlFor="email" error={errors.email}>
                <Input
                  id="email"
                  type="email"
                  autoComplete="email"
                  required
                  maxLength={255}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  aria-invalid={errors.email ? true : undefined}
                />
              </Field>

              <Field
                label="@ do Instagram"
                htmlFor="ig"
                hint="A conta precisa ser profissional (Criador ou Empresa)"
                error={errors.ig}
              >
                <Input
                  id="ig"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  placeholder="@seuperfil"
                  required
                  value={ig}
                  onChange={(e) => setIg(e.target.value)}
                  aria-invalid={errors.ig ? true : undefined}
                />
              </Field>

              <Field label="Como pretende usar? (opcional)" htmlFor="message">
                <Textarea
                  id="message"
                  maxLength={MESSAGE_MAX}
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                />
                <p className="mt-1 text-right text-xs text-fg-3">
                  {message.length}/{MESSAGE_MAX}
                </p>
              </Field>

              {/* Honeypot: fora da tela e do teclado. */}
              <div aria-hidden="true" className="absolute -left-[9999px] h-0 w-0 overflow-hidden">
                <label htmlFor="website">Não preencha este campo</label>
                <input
                  id="website"
                  name="website"
                  tabIndex={-1}
                  autoComplete="off"
                  value={website}
                  onChange={(e) => setWebsite(e.target.value)}
                />
              </div>
            </div>

            {error && (
              <p role="alert" className="mt-3 text-[13px] text-negative">
                {error}
              </p>
            )}

            <Button
              type="submit"
              variant="primary"
              disabled={loading || !name.trim() || !email || !ig}
              className="mt-5 w-full"
            >
              {loading ? "Enviando" : "Pedir acesso"}
            </Button>

            <p className="mt-4 text-[13px] text-fg-3">
              Já tem conta?{" "}
              <Link href="/entrar" className="text-fg-2 underline hover:text-fg">
                Entrar
              </Link>
            </p>
          </form>
        )}
      </Card>
    </main>
  );
}
