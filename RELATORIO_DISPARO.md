# Relatório: automação de DM disparando três vezes

Plano: `DISPARO_DUPLICADO_PLAN.md`. Branch: `fix/disparo-duplicado`, criada a
partir de `d651550` (= `origin/main`). Sem merge e sem push.

## Causa (confirmada em teste, falta confirmar em produção)

No código antigo (`d651550`), uma DM com `mid` de 162 caracteres passada pelo
worker de verdade (Postgres descartável, Meta falsa) deu:

- 3 envios;
- evento `failed` com 3 tentativas e
  `value too long for type character varying(64)`;
- 3 mensagens recebidas, 3 enviadas e nenhuma linha em `message_logs`.

## Correção

- **Migração 0010:** `message_logs.comment_id` passa a 255; nova coluna
  `messages.mid` com índice único parcial `(account_id, mid)`.
- **Reserva antes do envio:** `claim` e `finish` nos caminhos de comentário, DM
  e retomada por resposta. A nova tentativa acha a chave e não reenvia.
- **Histórico:** a mesma DM recebida não é gravada duas vezes.

## Verificação

- `pytest` inteiro: 602 passando (eram 584).
- Backend na 8001, schema criado pelas migrações, Meta substituída por um
  transporte HTTP falso: POST de uma DM com `mid` longo, reenviado em seguida, e
  45 s de espera. Resultado: 1 envio, 1 evento `done` na 1ª tentativa,
  `message_logs` com a chave inteira e `sent`, 1 recebida e 1 enviada. O token
  não apareceu no log.

## Diferenças em relação ao plano

- **Downgrade:** só cortar a chave em 64 caracteres violaria o índice único,
  porque os `mid` compartilham um prefixo longo. Ficou
  `left(chave, 31) || ':' || md5(chave)`.
- **Execução já ativa no caminho de DM:** a chave reservada fica `skipped`, como
  no comentário.
- **Testes a mais:** erro no meio do envio, falha ao marcar `failed`, erro antes
  da reserva (continua sendo tentado de novo), chave já reservada.
- **Isolamento:** havia outra sessão no mesmo repositório. O trabalho foi feito
  num worktree separado, com o banco `octus_disparo`.

## Deploy

1. Merge de `fix/disparo-duplicado` na `main` e push.
2. O Render roda a migração 0010 sozinho. Nenhuma env nova.

Um evento que esteja esperando nova tentativa na hora do deploy ainda não tem
chave reservada: ele pode enviar mais uma vez, e então para.

## Antes ou depois: confirmar a causa em produção (só leitura)

```sql
select id, status, attempts, length(dedupe_key) as tam_chave,
       left(last_error, 160) as erro, created_at
from webhook_events
where kind = 'message'
order by id desc
limit 20;
```

Antes do deploy, o esperado no evento das 04:00 é `failed`, 3 tentativas,
`tam_chave` acima de 64 e o erro de `character varying(64)`.

## Teste ao vivo

1. Mande para a conta uma DM que dispare uma automação.
2. Confira no Instagram que chega **uma** resposta, e continue olhando por 3
   minutos (as repetições vinham aos 30 s e cerca de 2,5 min).
3. Rode a consulta acima: o evento novo deve estar `done`, com 1 tentativa.

## Histórico já duplicado (opcional, só leitura)

Nada foi apagado. Mensagens recebidas repetidas: mesmo contato, mesmo texto,
menos de 5 min depois da anterior.

```sql
with recebidas as (
  select id, account_id, contact_id, text, created_at,
         lag(id)         over w as id_anterior,
         lag(created_at) over w as anterior_em
  from messages
  where direction = 'in'
  window w as (partition by contact_id, text order by created_at, id)
)
select r.id, r.id_anterior, c.username, r.account_id, r.created_at,
       r.created_at - r.anterior_em as intervalo, left(r.text, 80) as texto
from recebidas r
join contacts c on c.id = r.contact_id
where r.created_at - r.anterior_em < interval '5 minutes'
order by r.created_at desc;
```

Cada linha é uma repetição (a original é `id_anterior` ou a anterior a ela). A
consulta também pega quem de fato mandou o mesmo texto duas vezes seguidas,
então confira antes de apagar. As respostas repetidas (`direction = 'out'`)
ficam logo depois de cada uma na conversa.

## Pendência encontrada (fora deste plano)

Se algo quebrar **no meio** do envio, a execução em `flow_runs` fica `running`
sem `waiting_for`. O worker não a retoma nem a apaga, e como só há uma execução
ativa por automação e contato, aquela automação passa a ignorar aquele contato.
O comportamento é anterior a esta correção. Sugestão: encerrar a execução como
`failed` no mesmo `except` que marca a chave.

## Junção com a branch das Conversas

`feat/conversas` mexe nos mesmos arquivos (`automation_engine.py`,
`crud/message.py`, `models/message.py`). A outra sessão já a reposicionou em
cima desta branch (a partir da D.3) e renumerou a migração dela para 0011. Faça o
merge desta branch primeiro.
