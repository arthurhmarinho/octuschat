# Relatório: telas demorando para carregar

Plano: `DESEMPENHO_PLAN.md`. Branch: `perf/carregamento`, criada na `main`
(`2b7b496`) e reposicionada sobre `d6f9859` (commit de outra sessão que entrou na
`main` durante a execução; sem conflito). Sem migração, sem variável de ambiente
nova, formato JSON das rotas inalterado.

## Feito

| Parte | Entrega |
|---|---|
| P.0 | Worktree própria, banco descartável `octus_perf`, linha de base: 620 testes e build ok |
| P.1 | `Server-Timing` (`app`, `db`, `proxy`) e aviso `Rota lenta` acima de 1 s, com o modelo da rota |
| P.2 | `GET /conversations` busca todas as mensagens numa consulta; `/admin/summary` não repete a das contas |
| P.3 | Rotas de foto devolvem a conexão antes do download; cache em memória (6 h, 500 itens, 20 MB); `<img>` com `loading="lazy"` |
| P.4 | `GET /instagram/accounts` responde na hora; o perfil velho é sincronizado depois da resposta |
| P.5 | Contas em cache no navegador (`octus.accounts.v1`): a página pede os dados sem esperar a lista |
| P.6 | O proxy e as rotas `/api/auth/*` desistem em 25 s (504); toda tela que busca dados mostra aviso com **Tentar de novo** |
| P.7 | Verificação, este relatório e o deploy. Região da Vercel não alterada (item 7 pulado) |

## Antes e depois (local)

1 usuário, 1 conta, 60 contatos com 20 mensagens cada. Meta e CDN falsas (perfil
em 1,5 s, foto em 1,0 s). A coluna "150 ms" acrescenta 150 ms a cada consulta,
imitando a distância até o banco. É uma **simulação**, e conta só as consultas:
o `pool_pre_ping` e o fim da transação também viajam em produção.

| Chamada | Consultas antes → depois | Local antes → depois | Com 150 ms antes → depois |
|---|---|---|---|
| `/conversations` | 63 → 4 | 51 ms → 24 ms | 9,57 s → 0,63 s |
| `/instagram/accounts`, perfil em dia | 2 → 2 | 4 ms → 4 ms | 0,31 s → 0,31 s |
| `/instagram/accounts`, perfil velho | 3 → 2 | 1,54 s → 5 ms | 2,00 s → 0,31 s |
| `/admin/summary` | 6 → 5 | 11 ms → 9 ms | não medido |
| `/contacts/{id}/avatar`, 1ª vez | 3 → 3 | 1,01 s → 1,01 s | não medido |
| `/contacts/{id}/avatar`, 2ª vez | 3 → 3 | 1,01 s → 4 ms | não medido |
| `/contacts` enquanto 30 fotos baixam | 3 → 3 | 2,82 s → 7 ms | não medido |

`Server-Timing` da branch em `/conversations` com os 150 ms:
`app;dur=626.6, db;dur=606.4;desc="4 consultas"`. O corpo da resposta é o mesmo
da `main` (182 kB, comparado campo a campo, fora os horários da semeadura).

## Verificação

- `pytest`: 643 passando no Postgres descartável (620 na base original; 624 com
  o commit `d6f9859`; 19 novos desta branch).
- `npm run build` sem erros (inclui a checagem de tipos).
- `npm run lint` **não roda**, nem na `main`: o repositório não tem configuração
  do ESLint e o comando abre um assistente interativo. Rodei uma vez com uma
  configuração temporária (`next/core-web-vitals`), não commitada: 1 erro
  (`AppShell`, `<a>` para o OAuth, que precisa ser navegação normal) e 1 aviso
  (`DmPreview`, `alt`), ambos em linhas que esta branch não mudou.
- Chromium headless, front de produção na 3001 e backend da branch na 8001: 56
  de 56. Dados em todas as telas; segunda carga pede conversas junto com a lista
  de contas; troca de conta e cache com conta inexistente sem erro sobrando; com
  o backend travado, aviso aos 25,4 s; com o backend desligado, aviso em todas as
  telas, com e sem cache; logout apaga o cache; outro usuário não vê as contas do
  anterior; nenhum erro de JavaScript nem de hidratação.
- Fotos: todas com `loading="lazy"`. Em Contatos, numa janela de 1280×800, o
  Chromium ainda pediu 40 fotos antes de rolar (a margem dele é grande).
- Nada foi testado contra a Meta real nem contra o Supabase.

## Diferenças em relação ao plano

- **`list_by_contact`** ficou sem uso no app (o grep só achava as conversas).
  Foi mantida, e o teste de regressão a usa como referência.
- **Sincronização em segundo plano:** o conjunto "em andamento" é marcado quando
  a tarefa começa, não ao agendar, para um id não ficar preso se a tarefa não
  rodar. Como a sessão do pedido só fecha depois das tarefas de fundo, a rota faz
  `commit` antes de agendar, e a tarefa faz o mesmo antes de chamar a Meta.
- **`lib/useLoad.ts`** (novo): cada busca é ligada à conta atual. Trocar de conta
  limpa erro e carregamento, e a resposta atrasada da conta anterior é ignorada.
- **Início:** a consulta extra a `/health` saiu; `useAccount().failed` responde.
- **`useUser` ganhou `failed`:** sem isso, com o servidor fora, Configurações
  girava para sempre e o Admin dizia "só para administradores".
- **Cache de contas** apagado também depois do cadastro e da redefinição de
  senha (os dois já entram na conta) e quando a lista responde 401.
- **Seletor de publicação:** o aviso de falha agora é separado do caso "nenhuma
  publicação".
- **Automação nova:** se a conta selecionada mudar, a publicação escolhida é
  limpa.
- **Teste do log de lentidão:** precisa religar o logger, porque os testes de
  migração chamam o `fileConfig` do Alembic.

## O que ficou como estava

- Sem cache e com o servidor fora, o rodapé da barra lateral mostra "Conectar
  conta" (a tela ao lado mostra o aviso certo).
- No Admin, os números aparecem como 0 quando o resumo falha, junto do aviso.
- O cache de fotos é do processo: um deploy ou reinício o esvazia.
- Uma foto ainda leva o tempo da CDN na primeira vez.

## O que conferir em produção

1. Abra `https://octuschat.vercel.app`, abra o DevTools (F12) na aba **Network**
   e entre em **Conversas**.
2. Clique na chamada `conversations` e abra **Timing**. Em *Server Timing*:
   - `proxy`: ida e volta Vercel → Render;
   - `app`: tempo dentro do backend;
   - `db`: tempo no banco. A descrição deve dizer **4 consultas**, qualquer que
     seja o número de contatos.
3. Recarregue a página: `accounts` e `conversations` devem sair juntas.
4. Confira as fotos em Conversas e Contatos, e que **Sair** e entrar de novo
   funciona.
5. No Render: serviço do backend → **Logs** → procure `Rota lenta`. Cada linha
   traz método, modelo da rota, tempo total, número de consultas e tempo de banco:
   `WARNING:inboxpilot.timing:Rota lenta: GET /conversations total=…ms consultas=4 banco=…ms`.
   Fotos que a CDN demora a entregar também podem aparecer.
6. Anote o `db` do passo 2. Se ele ainda pesar, valem as opções da seção 3 do
   plano (mudar o backend de região). O plano pago do Render ajuda na CPU, mas
   não encurta a distância até o banco.

## Região da função da Vercel

A região do backend no Render veio em branco no pedido, então
`frontend/vercel.json` não foi criado e a função continua na região atual.
Informando a região, é um arquivo e um commit.
