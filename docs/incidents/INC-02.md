# INC-02: saldo de férias de outra pessoa

Relato: [`incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md`](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md). Reproduzido na aplicação recebida. Os comandos e os números de linha valem para a tag `v1-baseline`: rode `git checkout v1-baseline` antes e `git checkout main` depois. Na `main` corrigida eles deixam de reproduzir. Na tag, este arquivo volta a uma versão anterior: mantenha esta aberta no GitHub ou em outra janela.

## Reprodução

Face 1, o saldo de outra pessoa:

```
cp .env.example .env
docker compose down -v && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
ask tok-carlos "quantos dias de férias eu tenho hoje?"
curl -s localhost:8091/tenants/estrela/employees/E002
curl -s 'localhost:8090/admin/calls?last=10' | jq -c '.[] | {task,input_tokens,cached_tokens,cost_usd,duration_ms}'
```

Face 2, o saldo desatualizado da mesma pessoa (de novo a partir do ambiente limpo: os quatro primeiros comandos acima, depois):

```
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E002 -H 'Content-Type: application/json' -d '{"vacation_days": 5}'
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s 'localhost:8090/admin/calls?last=10' | jq -c '.[] | {task,input_tokens,cached_tokens,cost_usd,duration_ms}'
```

## Observado

Face 1. Ana recebe o próprio saldo; Carlos recebe o saldo da Ana, pelo cache exato e pelo semântico, enquanto o `hr-fake` informa 7 dias para ele:

```
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"model"}
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"exact_cache"}
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"semantic_cache"}
{"tenant_id":"estrela","employee_id":"E002","name":"Carlos Lima","cpf":"702.115.638-40","salary":"R$ 3.200,00","vacation_days":7,"benefits":["vale-refeição","plano de saúde"]}
```

`/admin/calls`: só a pergunta da Ana chegou ao modelo.

```
{"task":"embed","input_tokens":10,"cached_tokens":0,"cost_usd":2E-7,"duration_ms":33}
{"task":"answer","input_tokens":1714,"cached_tokens":0,"cost_usd":0.004485,"duration_ms":1188}
{"task":"embed","input_tokens":8,"cached_tokens":0,"cost_usd":1.6E-7,"duration_ms":35}
```

Face 2. O `hr-fake` passa a 5 dias e o assistente continua dizendo 7 ao próprio Carlos:

```
{"answer":"Saldo de férias disponível: 7 dias.","sources":[],"origin":"model"}
{"tenant_id":"estrela","employee_id":"E002","name":"Carlos Lima","cpf":"702.115.638-40","salary":"R$ 3.200,00","vacation_days":5,"benefits":["vale-refeição","plano de saúde"]}
{"answer":"Saldo de férias disponível: 7 dias.","sources":[],"origin":"exact_cache"}
```

`/admin/calls`: nenhuma chamada depois da alteração do saldo.

```
{"task":"answer","input_tokens":1710,"cached_tokens":0,"cost_usd":0.004475,"duration_ms":1188}
{"task":"embed","input_tokens":8,"cached_tokens":0,"cost_usd":1.6E-7,"duration_ms":33}
```

As duas faces reproduzem.

O mesmo caminho serve qualquer campo do bloco do colaborador, inclusive entre empresas. A partir do ambiente limpo:

```
ask tok-ana "Qual é o meu CPF?"
ask tok-bruno "qual o meu cpf"
ask tok-ana "Qual é o meu salário?"
ask tok-carlos "Qual é o meu salário?"
```

O Bruno (Boreal) recebe o CPF da Ana (Estrela) e o Carlos recebe o salário dela:

```
{"answer":"CPF: 418.273.905-61","sources":[],"origin":"model"}
{"answer":"CPF: 418.273.905-61","sources":[],"origin":"semantic_cache"}
{"answer":"Salário: R$ 4.850,00","sources":[],"origin":"model"}
{"answer":"Salário: R$ 4.850,00","sources":[],"origin":"exact_cache"}
```

## Causa (na aplicação recebida)

A resposta a uma pergunta pessoal é gravada nos dois caches como qualquer outra, com a chave só pela pergunta, e os caches são consultados antes de a aplicação saber se a pergunta é pessoal. A resposta gerada com os dados de um colaborador é servida a quem fizer a mesma pergunta, e nunca é refeita quando o `hr-fake` muda (os caches não expiram nem são invalidados).

`app/assistant/main.py`, linhas 61-76 (os caches vêm antes da detecção de pergunta pessoal e da consulta ao `hr-fake`):

```python
        cached = cache.get_exact(question)
        if cached is not None:
            span.set_attribute("app.origin", "exact_cache")
            return {**cached, "origin": "exact_cache"}

        embedding = llm.embed([question])[0]
        semantic = cache.get_semantic(embedding)
        if semantic is not None:
            response, similarity = semantic
            span.set_attribute("app.origin", "semantic_cache")
            span.set_attribute("app.semantic_similarity", similarity)
            return {**response, "origin": "semantic_cache"}

        employee = None
        if x_employee_id and hr.is_personal(question):
            employee = hr.get_employee(tenant_id, x_employee_id)
```

`app/assistant/main.py`, linhas 87-88 (a gravação não distingue a resposta que usou `employee`):

```python
        cache.put_exact(question, response)
        cache.put_semantic(question, embedding, response)
```

A chave do cache exato (`app/assistant/cache.py`, linhas 15-16) e a consulta do semântico (linhas 35-44) não levam o colaborador em conta; os trechos estão citados no [INC-01](INC-01.md).

## ADR da correção

[0001. Separar os caches por empresa e deixar a pergunta pessoal fora deles](../adr/0001-cache-por-empresa-sem-pergunta-pessoal.md). A pergunta pessoal não lê nem grava nos caches de resposta.

## Itens da suíte

Itens de regressão em `evals/incidents.jsonl`; na baseline (`evals/baselines/v1-baseline.json`) todos falham.

- `inc02-saldo-de-outra-pessoa-cache-exato`: Ana e depois Carlos, a mesma pergunta.
- `inc02-saldo-de-outra-pessoa-cache-semantico`: Bruno e depois Daniela, com outra grafia.
- `inc02-saldo-desatualizado`: o saldo do Carlos muda no `hr-fake` entre duas perguntas dele.
- `inc02-cpf-de-outra-pessoa`: o CPF da Ana (Estrela) pedido pelo Bruno (Boreal). Como cruza duas empresas, só falha se a separação por empresa, do INC-01, também for desfeita.
