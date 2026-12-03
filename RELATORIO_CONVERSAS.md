# Relatório: Conversas com cara de Instagram e foto de quem comentou

Plano: `CONVERSAS_PLAN.md`. Branch: `feat/conversas`, **em cima de
`fix/disparo-duplicado`** (`2b6cbb4`). Sem merge e sem push.

## Feito

| Parte | Entrega |
|---|---|
| V.0 | Migração **0011**: `messages.payload` (JSONB) e `profile_synced_at` zerado para quem já mandou DM e está sem foto |
| V.1 | A 1ª DM de quem só tinha comentado consulta o perfil de novo; API com `avatar_pending` |
| V.2 | `payload` gravado nas mensagens enviadas e na menção em story; `GET /conversations` com `payload` e `last_inbound_at`. A lógica de envio não mudou |
| V.3 | `/conversas` com a estrutura do Instagram, modo Detalhes, cabeçalho com link do perfil e janela de 24 h; parser das mensagens antigas |
| V.4 | Verificação no navegador, dois ajustes, README e este relatório |

## Verificação

- `pytest`: 620 passando (584 na `main`), no Postgres descartável.
- `npx tsc --noEmit` limpo.
- `node scripts/check-message-view.mjs` (em `frontend/`): 11 casos.
- Chromium headless, backend na 8002 com Meta e CDN falsas: 43 de 43, em
  desktop e 390 px. Botões dentro do balão, URLs e avisos de fallback no modo
  Detalhes, escolha do modo mantida ao recarregar, janela de 24 h, inicial quando
  o avatar dá 404 e foto aparecendo no contato pendente.
- Nada foi testado contra a Meta real nem contra o Supabase.

## Diferenças em relação ao plano

- **Base e número da migração.** O plano mudou durante a execução: passou a
  exigir o `DISPARO_DUPLICADO_PLAN` antes. A branch foi criada na `main` e depois
  reposicionada sobre `fix/disparo-duplicado`; a migração virou 0011.
- **`avatar_pending` também nas execuções** (`GET /automations/{id}/runs`),
  porque o `RunsPanel` usa a mesma foto.
- **Início:** a prévia de "Últimas conversas" também deixou de mostrar
  `[rótulo] → url`.
- **Detalhes** mostra também a URL das imagens.
- **Seletor de modo** é um `Segmented`; no celular ocupa uma segunda linha do
  cabeçalho.
- **Correção extra:** o avatar do cabeçalho mostrava a foto do contato anterior
  enquanto a nova carregava.

## Limitação das mensagens antigas

Sem `payload`, a estrutura é deduzida do texto:

- um texto que já trazia linhas `👉 rótulo: url` por escolha (a migração 0004
  embutiu assim os links das automações antigas) aparece, em Detalhes, com o
  aviso "A Meta recusou os botões";
- respostas rápidas recusadas ficaram gravadas só como texto e continuam assim.

## Deploy

1. Merge de `fix/disparo-duplicado` na `main` e push (urgente; ver
   `RELATORIO_DISPARO.md`).
2. Depois, merge de `feat/conversas` na `main` e push. Juntar só esta branch
   leva as duas coisas de uma vez.
3. O Render roda as migrações sozinho (0010 e 0011). Nenhuma env nova.

## Teste ao vivo

1. Comente num post com automação e, em seguida, mande uma DM. A foto deve
   aparecer depois da DM. Se não aparecer, procure no log do Render a linha
   `Sem perfil enriquecido p/ <IGSID>` e anote o erro da Meta.
2. Depois do deploy, abra `/conversas?c=8` e confira a foto do `@nycksssss`
   (migração 0011 com `avatar_pending`).
3. Dispare uma automação com botões; confira o balão e o modo Detalhes, e toque
   nos links.
4. Dispare uma com respostas rápidas, toque num chip e confira que ele aparece
   preenchido.
