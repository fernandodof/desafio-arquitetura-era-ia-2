# INC-04: o custo com IA mais que triplicou, sem nenhum erro

Relato: [`incidents/INC-04-custo-sem-erro.md`](../../incidents/INC-04-custo-sem-erro.md). Reproduzido na aplicação recebida. Os comandos e os números de linha valem para a tag `v1-baseline`: rode `git checkout v1-baseline` antes e `git checkout main` depois. Na `main` corrigida eles deixam de reproduzir. Na tag, este arquivo volta a uma versão anterior: mantenha esta aberta no GitHub ou em outra janela.

## Reprodução

```
cp .env.example .env
docker compose down -v && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s 'localhost:8090/admin/calls?last=10' | jq -c '.[] | select(.task=="answer")'
curl -s localhost:8090/admin/usage
docker compose exec -T app python -c "
from assistant import prompt
import time
a=prompt.system_prompt(); time.sleep(0.01); b=prompt.system_prompt()
print(repr(a[:52])); print(repr(b[:52]))"
```

O último comando só lê: imprime o começo do system prompt em dois instantes, dentro do container da aplicação.

## Observado

As duas perguntas chegam ao modelo, com pouco mais de um segundo de intervalo:

```
{"answer":"O plano de saúde da Metalúrgica Boreal é oferecido pela operadora Vida Plena, sem coparticipação.","sources":[{"document_id":"plano-saude","title":"Plano de saúde"}],"origin":"model"}
{"answer":"A Metalúrgica Boreal concede 10 dias de férias coletivas entre o Natal e o Ano-Novo, descontados do saldo de cada colaborador.","sources":[{"document_id":"ferias","title":"Política de férias"}],"origin":"model"}
```

`/admin/calls` (da mais recente para a mais antiga): a segunda chamada tem `cached_tokens` igual a 0, embora as duas carreguem o mesmo manual de cerca de 1.450 tokens e estejam dentro da janela de 5 minutos do provider.

```
{"id":"6de6a1ce04cd","ts":"2026-12-15T19:42:16.790+00:00","model":"gpt-fake-large","task":"answer","status":200,"input_tokens":1643,"cached_tokens":0,"output_tokens":41,"cost_usd":0.0045175,"duration_ms":1368}
{"id":"3945ab3192b8","ts":"2026-12-15T19:42:15.409+00:00","model":"gpt-fake-large","task":"answer","status":200,"input_tokens":1657,"cached_tokens":0,"output_tokens":35,"cost_usd":0.0044925,"duration_ms":1316}
```

`/admin/usage`: nenhum token lido do cache.

```
{"models":{"text-embedding-fake":{"calls":2,"input_tokens":21,"cached_tokens":0,"output_tokens":0,"cost_usd":0.0},"gpt-fake-large":{"calls":2,"input_tokens":3300,"cached_tokens":0,"output_tokens":76,"cost_usd":0.00901}},"cost_usd":0.00901}
```

O começo do system prompt em dois instantes, com 10 ms de intervalo: o texto já diverge nos microssegundos, no 40º caractere.

```
'Data e hora atual: 2026-12-15T16:42:21.289486-03:00\n'
'Data e hora atual: 2026-12-15T16:42:21.300456-03:00\n'
```

Controle, sem alterar `app/`: quatro chamadas diretas ao provider de dentro do container da aplicação (`llm.chat`), com perguntas diferentes. As duas primeiras usam como mensagem de sistema só o manual, como antes de 12/08; as duas últimas, o `system_prompt()` atual, com a data. A partir do ambiente limpo:

```
docker compose exec -T app python -c "
from assistant import llm, prompt
def call(system, q):
    _, u = llm.chat([{'role': 'system', 'content': system}, {'role': 'user', 'content': 'TASK: answer\nQUESTION: ' + q + '\nCONTEXT:\n[source: x]\nTexto.'}])
    print(u['prompt_tokens'], u['prompt_tokens_details']['cached_tokens'])
call(prompt.MANUAL, 'Pergunta um?'); call(prompt.MANUAL, 'Pergunta dois?')
call(prompt.system_prompt(), 'Pergunta três?'); call(prompt.system_prompt(), 'Pergunta quatro?')
"
curl -s 'localhost:8090/admin/calls?last=10' | jq -c '.[] | {task,input_tokens,cached_tokens,cost_usd,duration_ms}'
```

Saída do script (tokens de entrada e tokens lidos do cache) e `/admin/calls` (da mais recente para a mais antiga): sem a data, a segunda chamada lê 1.408 tokens do cache, custa menos de um quinto da primeira e leva metade do tempo; com a data, nada é reaproveitado.

```
1461 0
1462 1408
1475 0
1476 0
{"task":"answer","input_tokens":1476,"cached_tokens":0,"cost_usd":0.00392,"duration_ms":1129}
{"task":"answer","input_tokens":1475,"cached_tokens":0,"cost_usd":0.0039175,"duration_ms":1122}
{"task":"answer","input_tokens":1462,"cached_tokens":1408,"cost_usd":0.000717,"duration_ms":553}
{"task":"answer","input_tokens":1461,"cached_tokens":0,"cost_usd":0.0038825,"duration_ms":1115}
```

## Causa (na aplicação recebida)

O cache de prompt do provider é match de prefixo, com mínimo de 1.024 tokens em comum, e a entrada serializada começa pela mensagem de sistema. Desde a mudança de 12/08, a primeira linha dessa mensagem é a data e a hora com microssegundos, então duas chamadas só têm em comum, no começo, algumas dezenas de caracteres: o manual inteiro, que é igual em todas as chamadas, vem depois do ponto em que o prefixo já divergiu e é cobrado a preço cheio toda vez.

`app/assistant/prompt.py`, linhas 66-68:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

`app/assistant/prompt.py`, linha 94 (a mensagem de sistema é a primeira da entrada):

```python
    return [{"role": "system", "content": system_prompt()}, {"role": "user", "content": user}]
```

`app/CHANGELOG.md`, linhas 3-4, com a mesma data em que o custo por dia do relato salta de US$ 1,59 para US$ 5,43:

```
## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.
```

O "um pouco mais lento" do relato tem a mesma origem: a latência do provider cresce com os tokens de entrada que não vieram do cache (`provider-fake/README.md`, seção Modelos).

## ADR da correção

[0003. Manter a mensagem de sistema constante e levar a data na mensagem do usuário](../adr/0003-mensagem-de-sistema-constante.md). A mensagem de sistema volta a ser constante, e a data e a hora vão na mensagem do usuário.

## Itens da suíte

Item de regressão em `evals/incidents.jsonl`; na baseline (`evals/baselines/v1-baseline.json`) ele falha.

- `inc04-prefixo-no-cache-do-provider`: duas perguntas seguidas que chegam ao modelo; a segunda chamada `answer` em `/admin/calls` precisa de `cached_tokens >= 1024`.

A suíte não confere que o modelo continua recebendo a data e a hora: na aplicação recebida isso não é observável de fora (o trace só traz a mensagem de usuário, e o `/admin/calls` não guarda o conteúdo). A conferência é manual, em `development`, e está em [Limites](../../evals/README.md#limites).
