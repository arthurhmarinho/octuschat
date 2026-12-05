# Octus Chat

Automação de DMs do Instagram no estilo **ManyChat**: conecte uma conta
profissional do Instagram e dispare mensagens automáticas quando alguém
comentar em um post, mandar uma **palavra-chave** na DM ou interagir com um
story.

## Stack

| Camada     | Tecnologia                                         |
| ---------- | -------------------------------------------------- |
| Frontend   | Next.js 15 + React 19 + TypeScript + Tailwind      |
| Backend    | Python + FastAPI (async)                           |
| Banco      | Postgres (Supabase free tier)                      |
| ORM        | SQLAlchemy 2 async + psycopg3 · migrações Alembic  |
| Integração | Meta Graph API (Instagram API with Instagram Login)|
| Deploy     | Frontend → Vercel · Backend → Render (Docker)      |

## Estrutura do backend (em camadas)

```
backend/
├── Dockerfile / Procfile / render.yaml   # deploy (roda as migrações no boot)
├── requirements.txt / requirements-dev.txt
├── alembic.ini + alembic/versions/       # migrações do schema
├── scripts/
│   ├── check_schema.py                   # compara banco × models (só leitura)
│   └── rotate_token_key.py               # recifra tokens com a chave nova
├── tests/                                # pytest
└── app/
    ├── main.py                 # entrypoint + lifespan (sobe o worker)
    ├── core/
    │   ├── config.py           # settings via .env (pydantic-settings)
    │   ├── database.py         # engine async + Base + get_session
    │   ├── auth.py             # segredo da API + state do OAuth
    │   ├── crypto.py           # Fernet dos tokens da Meta
    │   └── security.py         # assinatura do webhook + remoção de segredos
    ├── models/                 # ORM (contas, automações, contatos, mensagens,
    │                           #      message_logs, webhook_events)
    ├── schemas/                # contratos da API (Pydantic)
    ├── crud/                   # acesso a dados isolado
    ├── services/
    │   ├── instagram_api.py    # cliente da Graph API (token no header)
    │   ├── token_service.py    # único lugar que cifra/decifra o token
    │   ├── automation_engine.py# regra: evento → automação → DMs
    │   ├── flow_runner.py      # flow em grafo (mensagens + condições)
    │   ├── webhook_events.py   # corpo do webhook → eventos da fila
    │   └── send_limiter.py     # ponto de extensão p/ rate limit por conta
    ├── workers/
    │   └── webhook_worker.py   # consome a fila (SKIP LOCKED)
    └── routers/
        ├── health.py
        ├── webhooks.py         # webhook da Meta: enfileira e responde 200
        ├── instagram.py        # OAuth connect/callback + diagnóstico
        ├── automations.py      # CRUD de automações
        ├── contacts.py
        └── conversations.py
```

**Fluxo principal:** a Meta chama `POST /webhooks/instagram` → o endpoint
valida a assinatura, grava cada comentário/mensagem em `webhook_events`
(reenvios são descartados pela `dedupe_key`) e responde **200 na hora** → o
worker pega os eventos com `SELECT … FOR UPDATE SKIP LOCKED` e chama o
`automation_engine`, que encontra a automação, envia a DM (e o flow) e
registra em `message_logs` (evita responder 2x).

### Segurança

- **Login:** por e-mail e senha (usuários na tabela `users`, senha com scrypt).
  Quem valida é o backend (`POST /auth/login`); o Next grava um cookie httpOnly
  `<uid>.<exp>.<hmac>`, assinado com `SESSION_SECRET`. Cada usuário vê só as
  contas do Instagram que são dele (`instagram_accounts.owner_user_id`).
- **API:** o browser nunca fala direto com o backend. O route handler
  `frontend/app/api/backend/[...path]` confere a sessão e injeta, server-side,
  `X-Octus-Secret` e `X-Octus-User` (o usuário da sessão; um `X-Octus-User`
  vindo do browser é ignorado). O backend recusa qualquer chamada sem o
  segredo e sem um usuário válido, exceto `/health`, o webhook da Meta
  (verificado pela assinatura) e o callback do OAuth (verificado pelo `state`
  assinado, que carrega o id de quem iniciou a conexão). Conta de outro
  usuário responde **404**, igual a uma conta que não existe.
- **Tokens da Meta:** cifrados no banco (Fernet, `TOKEN_ENCRYPTION_KEYS`),
  enviados no header `Authorization` e removidos de logs e mensagens de erro.

## Variáveis de ambiente

### Backend (`backend/.env` em dev · painel do Render em produção)

| Variável | Obrigatória | Para quê |
| --- | --- | --- |
| `DATABASE_URL` | sim | Postgres do app. No Supabase: *Transaction pooler* (porta 6543), prefixo `postgresql+psycopg://` |
| `MIGRATIONS_DATABASE_URL` | não | URL só para as migrações. No Supabase: *Session pooler* (porta 5432). Vazio = usa `DATABASE_URL` |
| `API_SECRET` | sim | Segredo compartilhado com o proxy do frontend. Vazio = API recusa tudo |
| `TOKEN_ENCRYPTION_KEYS` | sim | Chave(s) Fernet dos tokens, separadas por vírgula (a 1ª cifra). **Perder a chave = reconectar o Instagram** |
| `META_APP_ID` / `META_APP_SECRET` | sim | **ID do app do Instagram** (só números) e a chave dele (o secret também valida o webhook). Ver "Configuração da Meta" |
| `META_ROLES_URL` | não | Endereço da página **Funções do app** no painel da Meta, para o link do admin. Vazio = o link abre a lista de apps |
| `WEBHOOK_VERIFY_TOKEN` | sim | Token que você repete no painel da Meta |
| `OAUTH_REDIRECT_URI` | sim | `https://SEU_BACKEND/instagram/callback` |
| `FRONTEND_URL` | sim | Para onde o OAuth volta (ex.: `https://seu-app.vercel.app`) |
| `ENVIRONMENT` | não | `production` desliga `/docs` |
| `WEBHOOK_WORKER_ENABLED` | não | `true` (padrão) roda o worker dentro do servidor web |
| `GRAPH_API_VERSION` / `DB_ECHO` | não | `v21.0` / `false` |

Ao subir, o backend confere essas variáveis e registra no log um erro por
problema encontrado (linhas `Configuração: …`, só com o nome da variável, nunca o
valor). Ele **não** deixa de subir por isso, para o webhook não sair do ar. O
admin vê a mesma lista em **Admin → Visão geral** (`GET /admin/diagnostics`).

### Frontend (`frontend/.env.local` em dev · painel da Vercel em produção)

| Variável | Para quê |
| --- | --- |
| `BACKEND_URL` | URL do backend (ex.: `https://seu-backend.onrender.com`) |
| `SESSION_SECRET` | Assina o cookie de sessão (trocar = desloga todo mundo) |
| `BACKEND_API_SECRET` | **Mesmo valor** de `API_SECRET` do backend |

Gerar os segredos:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"   # API_SECRET, SESSION_SECRET
backend/.venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # TOKEN_ENCRYPTION_KEYS
```

## Banco de dados — Supabase (free)

1. Crie um projeto em https://supabase.com (free tier).
2. Clique em **Connect** e copie as strings do **Transaction pooler** (porta
   6543, para `DATABASE_URL`) e do **Session pooler** (porta 5432, para
   `MIGRATIONS_DATABASE_URL`). Troque o prefixo `postgresql://` por
   `postgresql+psycopg://`. Caracteres especiais na senha precisam ser
   codificados (`@` → `%40`, `,` → `%2C`…).
3. Trocar a senha do banco: **Database → Settings → Reset database password**
   (lembre de atualizar o `DATABASE_URL` do Render na sequência).

> O free tier pausa o projeto após ~1 semana de inatividade (reativa com 1 clique).

## Rodar local

### Backend

```bash
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env               # preencher (ver tabela acima)
.venv/bin/alembic upgrade head     # cria/atualiza as tabelas
.venv/bin/uvicorn app.main:app --reload   # http://localhost:8000 (docs em /docs)
```

> No Windows, use `.venv\Scripts\...` e `python run.py` no lugar do uvicorn
> (o psycopg async precisa do SelectorEventLoop).

### Frontend

```bash
cd frontend
npm install
cp .env.example .env.local         # BACKEND_URL, SESSION_SECRET, BACKEND_API_SECRET
npm run dev                        # http://localhost:3000 → tela de login (crie o 1º admin antes: ver "Usuários e testadores")
```

## Usuários e testadores

Não há cadastro aberto: entra quem recebe um **link de convite**, criado pelo
admin no painel. O backend não envia e-mail — o link é copiado e mandado por
WhatsApp, DM ou outro canal.

### Rotas do frontend

Slugs em português, minúsculos, sem acento. Coleção no plural, item por id,
criação em `/nova`. As URLs antigas (`/login`, `/automations`,
`/automations/new`, `/automations/:id/edit`) redirecionam (308) para as novas.

| Rota | Quem acessa | Conteúdo |
|---|---|---|
| `/entrar` | pública | login (antes `/login`) |
| `/solicitar-acesso` | pública | formulário de pedido de acesso |
| `/cadastro` | pública | criar conta pelo link de convite |
| `/redefinir-senha` | pública | redefinir a senha pelo link |
| `/privacidade`, `/exclusao-de-dados` | pública | URLs registradas na Meta: não mudam |
| `/` | logado | Início |
| `/primeiro-acesso`, `/conectar` | logado | troca de senha temporária; assistente do Instagram |
| `/automacoes`, `/automacoes/nova`, `/automacoes/[id]` | logado | lista, criação e editor (antes `/automations…`) |
| `/conversas`, `/contatos`, `/disparos`, `/ia`, `/configuracoes` | logado | — |
| `/admin` | admin | visão geral: números, avisos de configuração, últimos pedidos |
| `/admin/solicitacoes` | admin | pedidos de acesso (`?status=pending\|approved\|rejected\|all`) |
| `/admin/pessoas` | admin | usuários e convites; "Convidar pessoa" |

As rotas da API do backend (`/automations`, `/admin/...`, `/access-requests`) e
as internas do Next (`/api/auth/*`, `/api/backend/*`) não mudam.

### Convidar alguém

Enquanto o app da Meta estiver em **modo de desenvolvimento**, só conta do
Instagram adicionada como **Testador do Instagram** (e que aceitou o convite)
consegue autorizar o app. Quem não é testador vê um erro da própria Meta e não
volta para o painel. Adicionar o testador é manual, no painel da Meta, e o
backend **não envia e-mail**: o link chega à pessoa pelo dono.

**Pelo pedido de acesso (caminho normal):**

1. A pessoa abre `/solicitar-acesso` (divulgue esse link) e informa nome, e-mail
   e @ do Instagram. Limites: 3 pedidos por hora por IP (só o hash do IP é
   guardado), honeypot no formulário e teto de 200 pedidos pendentes (acima
   disso o formulário fecha e o painel avisa). Pedido repetido ou de e-mail que
   já tem conta responde igual, sem criar nada.
2. O dono vê os pedidos em **Admin → Solicitações** (a sidebar mostra quantos
   são novos) e clica **Aprovar**. Isso cria o convite de cadastro já preenchido.
3. Abre o bloco **Próximos passos**, que aparece **só agora**: (1) adicionar o @
   como **Testador do Instagram** na Meta (link *Funções do app na Meta*) e
   clicar **Já adicionei na Meta**; (2) mandar o link com **Enviar por e-mail**
   (abre o cliente de e-mail com a mensagem pronta), **Copiar mensagem** ou
   **Copiar link**. O link vale **7 dias** e serve uma vez. Perdeu?
   **Gerar novo link** invalida o anterior.
4. A linha mostra o andamento: *novo → aprovado (falta Meta) → aguardando
   cadastro → conta criada → ativo*, ou *convite venceu*.

**Sem pedido:** **Admin → Pessoas → Convidar pessoa** (nome, e-mail opcional e o
**@ do Instagram**), para quem não passou pelo formulário. O link e o passo da
Meta são os mesmos (**Já adicionei** na própria linha).

**A pessoa:** abre o link, cria a conta (senha de pelo menos 10 caracteres) e cai
no assistente **`/conectar`**:

1. deixar a conta **profissional** (Criador ou Empresa): *Instagram →
   Configurações → Tipo de conta e ferramentas*;
2. **aceitar o convite de testador** em
   https://www.instagram.com/accounts/manage_access/ → *Convites de testador*,
   logada no @ certo;
3. **Conectar Instagram**;
4. ativar **Permitir acesso às mensagens** (*Configurações → Mensagens e
   respostas aos stories → Ferramentas conectadas*) — sem isso, as DMs não chegam;
5. criar a primeira automação.

Os passos 1 e 4 são marcados pela própria pessoa (a API não informa isso com
segurança; fica guardado no navegador). Se ela conectar um @ diferente do
convidado, o assistente avisa, sem bloquear.

Em **Admin → Pessoas**, cada pessoa aparece como **Convite pendente**, **Aguardando
Instagram**, **Ativa** ou **Precisa reconectar**. Convite vencido sai da lista:
crie outro. Não há, pelo painel, como excluir usuário nem transferir uma conta do
Instagram entre usuários.

### Senha esquecida

**Admin → Pessoas → Gerar link de redefinição de senha**: link
`/redefinir-senha?c=…`, vale **24 horas** e serve uma vez (gerar outro invalida o
anterior). Quem o abre define a senha nova e já entra. Sessões abertas em outros
aparelhos continuam valendo (o cookie não é guardado no banco; para derrubar
todas, troque `SESSION_SECRET`).

### Pela linha de comando

Para criar o **primeiro admin** e para emergências (ex.: o próprio admin esqueceu
a senha). A partir de `backend/`, com o `.env` do ambiente alvo:

```bash
# o dono: admin, e fica com as contas do Instagram que ainda não têm dono
python -m scripts.create_user --email dono@x.com --name "Arthur" --admin --claim-orphans
# esqueceu a senha: gera outra temporária
python -m scripts.create_user --email dono@x.com --reset-password
```

O script imprime uma **senha temporária, uma única vez**, trocada no primeiro
acesso. `--claim-orphans` só vale com `--admin`; se houver contas sem dono e a
flag não vier, o script avisa. A migração 0005 não cria usuário.

### @ e foto sempre atualizados

A Meta não avisa quando alguém troca o @, então o backend reconsulta o perfil
(`services/profile_sync.py`): no callback do OAuth, a cada ~12 h no worker, depois
de listar as contas (se o perfil tiver mais de 6 h; a resposta não espera a Meta)
e pelo botão **Atualizar dados
do perfil** em Configurações (`POST /instagram/accounts/{id}/sync-profile`).
Contatos são reconsultados a cada 24 h, e também na **primeira DM** de quem só
tinha comentado (antes dela a Meta recusa o perfil por falta de consentimento).
As fotos são URLs assinadas da Meta que expiram, por isso nunca vão para a API
nem para log: o front pede a imagem ao backend em
`GET /instagram/accounts/{id}/avatar` e `GET /contacts/{id}/avatar`. A API marca
com `avatar_pending` o contato sem foto que ainda não foi consultado: pedir a
rota faz a consulta. As imagens baixadas ficam até 6 h em memória no backend.

### Conversas

Cada mensagem enviada grava, além do texto legível (`messages.text`), a
estrutura que saiu (`messages.payload`): botões, respostas rápidas, imagem e, se
a Meta recusou o formato, o fallback. `/conversas` desenha a mensagem como no
Instagram, nas cores do painel; **Detalhes** mostra as URLs, o tipo e o aviso de
fallback. Mensagens anteriores ao `payload` são interpretadas pelo texto
(`frontend/lib/messageView.ts`; casos em
`node scripts/check-message-view.mjs`, a partir de `frontend/`).

### Tempo das chamadas

Toda resposta do backend traz `Server-Timing` (`app` = tempo total, `db` = tempo
e número de consultas), e o proxy do Next acrescenta `proxy` (Vercel → backend).
Aparece no DevTools, em Network → a chamada → Timing. Requisições acima de 1 s
geram no log a linha `Rota lenta`, com o modelo da rota. O proxy desiste do
backend em 25 s (504).

### Saúde do token da Meta

A Meta invalida o token se a conta ficar parada por ~60 dias. O backend marca a
conta (`token_invalid_at`) quando a Meta responde com o código 190, e a tela
mostra "Reconectar" (banner no Início, ponto vermelho no seletor de conta).
O worker também renova, a cada ~12 h, os tokens que vencem em até 15 dias.

## Editor de fluxos

A automação é um **grafo** (`automations.graph`, versão 3; grafos v2 continuam
válidos). O editor (página da automação) é um canvas livre: arraste os nós, ligue
as saídas, use o **+** de uma saída para continuar o caminho, **Organizar** para
o layout automático (elkjs, carregado só ao clicar) e Ctrl/Cmd+Z para desfazer.
O backend valida o grafo sempre (`schemas/automation.py`); o front só espelha.

| Nó | O que faz | Saídas |
| --- | --- | --- |
| **Mensagem** | Texto, com botões de link **ou** respostas rápidas (não os dois) | `Próxima`; com respostas: uma por opção, `Outro texto` e `Sem resposta` |
| **Pergunta** | Envia o texto e espera a resposta; salva em `{{variável}}` | `Respondeu`, `Sem resposta` |
| **Condição** | Texto contém, contato novo, variável contém, variável existe | `Sim`, `Não` |
| **Imagem** | Envia uma imagem por URL (png/jpeg) | `Próxima` |
| **Esperar** | Atraso de 0,1 a 23 h | `Próxima` |

Variáveis no texto: `{{username}}` e `{{nome}}` (respostas de Perguntas); variável
inexistente vira vazio.

**Limites (Meta e plano):** texto de **1000 bytes UTF-8** (640 com botões de
link; o emoji pesa 4); até 3 botões de link; até 13 respostas rápidas, título de
até 20 caracteres; até 50 nós por fluxo; sem ciclos; no gatilho de comentário o
primeiro nó é uma mensagem (é a resposta privada).

**Janela de 24 h:** só a primeira mensagem de um comentário sai sem a janela. Tudo
o que vem depois exige que o contato tenha mandado uma DM nas últimas 24 h; sem
ela a execução termina como `expirada` e nada é enviado. Por isso os prazos de
espera (timeout de resposta e atraso) têm teto de **23 h**. Tocar numa resposta
rápida é uma DM: abre a janela.

**Execuções (`flow_runs`):** cada contato que entra num fluxo vira uma execução,
com uma **cópia do grafo** (editar a automação não quebra quem está no meio).
Só há uma execução ativa por automação e contato. A resposta do contato a uma
pergunta ou resposta rápida **captura** a DM antes de qualquer gatilho de
palavra-chave; o worker retoma os timeouts e atrasos vencidos. O estado é gravado
antes do envio (no máximo uma vez: uma queda perde o trecho, nunca duplica). A
aba **Execuções** da automação mostra onde cada contato parou e as respostas
coletadas; terminadas há mais de 30 dias são apagadas.

**Testar ao vivo (não verificado):** se a Meta aceita `quick_replies` na resposta
privada a um comentário (se recusar, cai para texto e registra
`quick_replies_unsupported_in_private_reply`); respostas rápidas não aparecem no
Instagram desktop; os limites de anexo de imagem divergem entre as páginas da Meta
(comece com png/jpeg pequeno).

## Migrações (Alembic)

O schema é gerido só pelo Alembic — o app **não** cria tabelas sozinho. Em
produção, o container roda `alembic upgrade head` antes de subir.

```bash
cd backend
.venv/bin/alembic upgrade head                          # aplica as pendentes
.venv/bin/alembic current                               # versão do banco
.venv/bin/alembic revision --autogenerate -m "descricao" # nova migração (revise o arquivo!)
.venv/bin/alembic downgrade -1                          # desfaz a última
.venv/bin/python -m scripts.check_schema                # banco × models, só leitura
```

| Revisão | O que faz |
| --- | --- |
| `0001` | Baseline do schema que já existia (o Supabase foi marcado com `alembic stamp 0001`) |
| `0002` | Cifra os tokens: `access_token` → `access_token_enc` (exige `TOKEN_ENCRYPTION_KEYS`) |
| `0003` | Cria a fila `webhook_events` |
| `0004` | Unifica o conteúdo das automações no grafo |
| `0005` | Usuários do painel, dono das contas do Instagram e marca de token recusado |
| `0006` | Execuções de flow (`flow_runs`) |
| `0007` | Convites por link (`user_invites`) — só cria tabela |

**Banco que já existia sem Alembic:** rode `check_schema` e, se conferir,
`alembic stamp 0001` (não rode `upgrade` na baseline).

**Rotação da chave dos tokens:** coloque a chave nova na frente
(`TOKEN_ENCRYPTION_KEYS=nova,antiga`), faça deploy, rode
`python -m scripts.rotate_token_key` e depois remova a antiga.

## Testes

```bash
cd backend
.venv/bin/pytest
```

Os testes de unidade (flow, assinatura, auth, criptografia, cliente da Meta
sem rede) rodam sem banco. Os que usam banco (fila de webhooks, usuários,
rotas por dono, engine, migrações) precisam de um Postgres **descartável** (o
schema é recriado a cada teste) e são pulados sem ele. **Nunca aponte
`TEST_DATABASE_URL` para o Supabase.** Com podman:

```bash
podman run -d --rm --name octus-test-pg -e POSTGRES_PASSWORD=test -e POSTGRES_DB=octus_test \
  -p 127.0.0.1:55432:5432 docker.io/library/postgres:17-alpine
TEST_DATABASE_URL=postgresql+psycopg://postgres:test@127.0.0.1:55432/octus_test .venv/bin/pytest
```

## Worker da fila de webhooks

Roda como task asyncio dentro do servidor web (lifespan), sem Redis:
acorda na hora quando chega um webhook e, ocioso, consulta a fila a cada 2 s.
Falhas são tentadas de novo (30 s, 2 min) e, na 3ª, o evento fica `failed`
em `webhook_events` para inspeção. Eventos presos em `processing` voltam à
fila após 5 min; os `done` são apagados após 14 dias.

Para rodar como processo separado no futuro: `python -m app.workers.webhook_worker`
e `WEBHOOK_WORKER_ENABLED=false` no serviço web.

## Deploy

- **Frontend → Vercel:** root `frontend/`, variáveis da tabela do frontend.
- **Backend → Render:** usa o `Dockerfile` (o `render.yaml` lista as
  variáveis). Deploy automático a cada push na `main`.
- **Multiusuário (migração 0005):** o backend novo exige `X-Octus-User` e o
  frontend antigo não manda, então **suba os dois juntos** (merge na `main`). O
  Render roda `alembic upgrade head`. Assim que terminar, rode
  `create_user --admin --claim-orphans` contra o banco de produção (cria o seu
  usuário e passa as contas existentes para você) e remova `ADMIN_PASSWORD` da
  Vercel. Enquanto isso não for feito, ninguém consegue entrar.
- **Ordem ao adicionar variável obrigatória nova:** configure no painel
  **antes** do push — senão a migração/boot falha (o Postgres desfaz a
  migração e o deploy anterior continua no ar).
- O plano free do Render dorme após ~15 min sem tráfego; o próprio webhook o
  acorda (a Meta reenvia se estourar o timeout, e a dedupe evita duplicar).
  Para as esperas dos fluxos dispararem na hora, ver a seção abaixo.

## Manter o backend acordado

O worker que retoma os nós **Esperar** e os prazos de **Pergunta** / respostas
rápidas roda dentro do servidor web. No plano grátis do Render a instância dorme
após ~15 min sem tráfego, e dormindo nada é retomado.

Crie um ping a cada **10 minutos** em `https://<backend>/health`, em um serviço
grátis como o [cron-job.org](https://cron-job.org) ou o
[UptimeRobot](https://uptimerobot.com). A rota é pública, aceita `GET` e `HEAD`
e não toca no banco.

**Sem o ping:** as esperas disparam **atrasadas**, só quando algo acorda o
servidor (um webhook ou alguém abrindo o painel). Se nesse momento já tiverem
passado **24 h** da última DM do contato, a execução termina como `expirada`
(`outside_window`) e nada é enviado.

A alternativa definitiva é um plano pago do Render, em que a instância não dorme.

## Configuração da Meta

1. Crie um app em https://developers.facebook.com/apps e adicione **Instagram**.
   `META_APP_ID` e `META_APP_SECRET` são o **ID e a chave secreta do app do
   Instagram**, da tela **Configuração da API com login do Instagram**. O ID tem
   só números. **Não** é o ID do app do Facebook, que aparece no topo do painel.
2. Webhook → `https://SEU_BACKEND/webhooks/instagram` com o `WEBHOOK_VERIFY_TOKEN`.
3. Assine os campos **comments** e **messages**.
4. Conecte a conta pelo painel: **Configurações → Conectar Instagram**.
5. Para o link **Funções do app na Meta** do admin abrir direto na página certa,
   abra essa página no painel, copie o endereço da barra do navegador e salve em
   `META_ROLES_URL`. O número nesse endereço é o ID do app da Meta, diferente do
   `META_APP_ID`.
6. Em dev, exponha o backend local com ngrok/cloudflared (a Meta exige HTTPS).
