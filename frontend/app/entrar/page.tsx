"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { Eye, EyeOff } from "lucide-react";
import { Button, Card, Field, IconButton, Input } from "@/components/ui";
import { clearAccountCache } from "@/lib/account";

/** Só aceita caminhos internos no `?next=` (evita open redirect). */
function safeNext(): string {
  const next = new URLSearchParams(window.location.search).get("next") || "/";
  return next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [visible, setVisible] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      if (res.ok) {
        const data = await res.json().catch(() => ({}));
        clearAccountCache();
        // Convite novo: a senha é temporária e precisa ser trocada antes de tudo.
        window.location.replace(data.must_change_password ? "/primeiro-acesso" : safeNext());
        return;
      }
      const data = await res.json().catch(() => ({}));
      setError(data.detail || "E-mail ou senha incorretos");
    } catch {
      setError("Não foi possível entrar. Verifique a conexão");
    }
    setLoading(false);
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-bg px-4">
      <Card padding="none" className="w-full max-w-[360px] rounded-panel p-6">
        <form onSubmit={onSubmit}>
          <h1 className="text-base font-medium text-fg">Octus Chat</h1>
          <p className="mb-6 mt-1 text-[13px] text-fg-2">Entre na sua conta</p>

          <div className="space-y-4">
          <Field label="E-mail" htmlFor="email">
            <Input
              id="email"
              type="email"
              autoComplete="username"
              autoFocus
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </Field>

          <Field label="Senha" htmlFor="password">
            <div className="relative">
              <Input
                id="password"
                type={visible ? "text" : "password"}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-invalid={error ? true : undefined}
                aria-describedby={error ? "login-error" : undefined}
                className="pr-10"
              />
              <IconButton
                icon={visible ? EyeOff : Eye}
                aria-label={visible ? "Ocultar senha" : "Mostrar senha"}
                aria-pressed={visible}
                onClick={() => setVisible((v) => !v)}
                className="absolute right-1 top-1/2 -translate-y-1/2"
              />
            </div>
          </Field>
          </div>

          {error && (
            <p id="login-error" role="alert" className="mt-3 text-[13px] text-negative">
              {error}
            </p>
          )}

          <Button
            type="submit"
            variant="primary"
            disabled={loading || !email || !password}
            className="mt-5 w-full"
          >
            {loading ? "Entrando" : "Entrar"}
          </Button>

          <p className="mt-4 text-[13px] text-fg-3">
            Não tem acesso?{" "}
            <Link href="/solicitar-acesso" className="text-fg-2 underline hover:text-fg">
              Pedir acesso
            </Link>
          </p>
          <p className="mt-1 text-[13px] text-fg-3">
            Recebeu um convite? Abra o link que te mandaram
          </p>
        </form>
      </Card>
    </main>
  );
}
