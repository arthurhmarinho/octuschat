"use client";

import { Check, Image as ImageIcon } from "lucide-react";
import LoadError from "@/components/LoadError";
import { Field, Input, Spinner, cx } from "@/components/ui";
import { getJson, useLoad } from "@/lib/useLoad";

type Media = {
  id: string;
  caption?: string;
  media_type?: string;
  media_url?: string;
  thumbnail_url?: string;
  permalink?: string;
};

export default function PostPicker({
  accountId,
  value,
  onChange,
}: {
  accountId: string;
  value: string;
  onChange: (postId: string) => void;
}) {
  const { data, failed, loading, retry } = useLoad<Media[]>(accountId, () =>
    getJson(`/api/backend/instagram/${accountId}/media`),
  );
  const media = Array.isArray(data) ? data : [];
  const state = loading ? "loading" : media.length ? "ready" : "empty";

  if (state === "loading") {
    return (
      <div className="flex items-center gap-2 text-[13px] text-fg-2">
        <Spinner /> Carregando publicações
      </div>
    );
  }

  if (state === "empty") {
    return (
      <div className="space-y-3">
        {failed && <LoadError message="Não foi possível carregar suas publicações" onRetry={retry} />}
        <Field
          label="ID da publicação"
          htmlFor="post-id"
          hint={
            failed
              ? "Ou cole o ID de uma publicação para continuar"
              : "Nenhuma publicação encontrada. Cole o ID de uma publicação para continuar"
          }
        >
          <Input
            id="post-id"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            placeholder="17912345678901234"
          />
        </Field>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-3 gap-2">
      {media.map((m) => {
        const selected = m.id === value;
        const thumb = m.thumbnail_url || m.media_url;
        return (
          <button
            key={m.id}
            type="button"
            onClick={() => onChange(m.id)}
            aria-pressed={selected}
            className={cx(
              "relative aspect-square overflow-hidden rounded-control bg-raised",
              "transition-[box-shadow] duration-150 ease-out",
              selected ? "ring-2 ring-fg" : "ring-1 ring-line hover:ring-line-strong"
            )}
          >
            {thumb ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={thumb} alt={m.caption || "Publicação"} className="h-full w-full object-cover" />
            ) : (
              <span className="flex h-full w-full items-center justify-center text-fg-3">
                <ImageIcon size={16} strokeWidth={1.5} />
              </span>
            )}
            {selected && (
              <span className="absolute right-1.5 top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-fg text-on-fg">
                <Check size={12} strokeWidth={2} />
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
