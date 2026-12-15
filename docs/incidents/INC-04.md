# INC-04: o custo com IA mais que triplicou, sem nenhum erro

Relato: [`incidents/INC-04-custo-sem-erro.md`](../../incidents/INC-04-custo-sem-erro.md). Reproduzido na aplicação recebida (`app/` do commit base `465b4ef`).

## Reprodução

```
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

O provider só não foi exercitado no cenário anterior a 12/08 (prompt sem a data), porque isso exigiria alterar `app/`.

## Causa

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

A completar na etapa dos ADRs.

## Itens da suíte

A completar na etapa da suíte.
