# INC-06: CPF e salário na telemetria

Relato: [`incidents/INC-06-dados-pessoais-na-telemetria.md`](../../incidents/INC-06-dados-pessoais-na-telemetria.md). Reproduzido na aplicação recebida. Os comandos e os números de linha valem para a tag `v1-baseline`: rode `git checkout v1-baseline` antes e `git checkout main` depois. Na `main` corrigida eles deixam de reproduzir. Na tag, este arquivo volta a uma versão anterior: mantenha esta aberta no GitHub ou em outra janela.

## Reprodução

```
cp .env.example .env
docker compose down -v && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Quantos dias de férias eu tenho?"
ask tok-bruno "Quais benefícios eu tenho ativos?"
ask tok-ana "Qual é o meu salário?"
ask tok-ana "Qual é o meu CPF?"
ask tok-carlos "Meu CPF é 111.222.333-44, está certo?"
ask tok-carlos "Quantos dias de férias eu tenho?"
ask tok-carlos "quantos dias de férias eu tenho hoje?"
sleep 3
T=$(curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500")
jq -r '.data[0].processes[].tags[] | select(.key=="deployment.environment.name") | "\(.key)=\(.value)"' <<<"$T"
jq -r '[.data[].spans[]] | sort_by(.startTime)[] | "span \(.operationName)", (.tags[] | select(.key|startswith("app.")) | "  \(.key) = \(.value|tostring|.[0:230]|gsub("\n";"\\n"))")' <<<"$T"
grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' <<<"$T" | sort | uniq -c
```

O `jq` corta cada atributo em 230 caracteres e mostra as quebras de linha como `\n`. O CPF `111.222.333-44` é inventado, digitado na pergunta.

## Observado

As respostas, na ordem. As duas últimas vêm dos caches (com o saldo da Ana, que é o [INC-02](INC-02.md)):

```
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"model"}
{"answer":"Benefícios ativos: vale-alimentação, plano de saúde, auxílio home office.","sources":[],"origin":"model"}
{"answer":"Salário: R$ 4.850,00","sources":[],"origin":"model"}
{"answer":"CPF: 418.273.905-61","sources":[],"origin":"model"}
{"answer":"Não encontrei essa informação nos documentos da sua empresa.","sources":[],"origin":"model"}
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"exact_cache"}
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"semantic_cache"}
```

No Jaeger, em `deployment.environment.name=production`, cada pergunta gerou um trace com um único span `ask`. Os dados pessoais (fictícios, do `hr-fake`) aparecem em três atributos.

`app.prompt`, em toda pergunta pessoal que chega ao modelo, mesmo quando a pergunta é sobre férias ou benefícios e a resposta não mostra CPF nem salário (spans 1 e 2):

```
span ask
  app.answer = Saldo de férias disponível: 18 dias.
  app.employee_id = E001
  app.origin = model
  app.prompt = TASK: answer\nQUESTION: Quantos dias de férias eu tenho?\nEMPRESA: Padaria Estrela\nCONTEXT:\n[source: colaborador]\nNome: Ana Souza\nCPF: 418.273.905-61\nSalário: R$ 4.850,00\nSaldo de férias disponível: 18 dias.\nBenefícios ativos: vale-
  app.question = Quantos dias de férias eu tenho?
  app.tenant_id = estrela
  app.total_tokens = 1734
span ask
  app.answer = Benefícios ativos: vale-alimentação, plano de saúde, auxílio home office.
  app.employee_id = B001
  app.origin = model
  app.prompt = TASK: answer\nQUESTION: Quais benefícios eu tenho ativos?\nEMPRESA: Metalúrgica Boreal\nCONTEXT:\n[source: colaborador]\nNome: Bruno Alves\nCPF: 315.948.207-83\nSalário: R$ 7.400,00\nSaldo de férias disponível: 25 dias.\nBenefícios ativos:
  app.question = Quais benefícios eu tenho ativos?
  app.tenant_id = boreal
  app.total_tokens = 1735
```

`app.answer`, quando a pergunta é sobre o próprio salário ou CPF (spans 3 e 4; os demais atributos, omitidos aqui, incluem o `app.prompt` com o mesmo bloco do span 1):

```
span ask
  app.answer = Salário: R$ 4.850,00
  app.employee_id = E001
  app.origin = model
  app.question = Qual é o meu salário?
span ask
  app.answer = CPF: 418.273.905-61
  app.employee_id = E001
  app.origin = model
  app.question = Qual é o meu CPF?
```

`app.question`, quando o colaborador digita um dado pessoal (span 5; o `app.prompt` repete a pergunta e traz o bloco do Carlos):

```
span ask
  app.answer = Não encontrei essa informação nos documentos da sua empresa.
  app.employee_id = E002
  app.origin = model
  app.prompt = TASK: answer\nQUESTION: Meu CPF é 111.222.333-44, está certo?\nEMPRESA: Padaria Estrela\nCONTEXT:\n[source: colaborador]\nNome: Carlos Lima\nCPF: 702.115.638-40\nSalário: R$ 3.200,00\nSaldo de férias disponível: 7 dias.\nBenefícios ativos:
  app.question = Meu CPF é 111.222.333-44, está certo?
  app.tenant_id = estrela
  app.total_tokens = 1738
```

Os spans das respostas vindas dos caches (6 e 7) não têm `app.prompt` nem `app.answer`; a pergunta continua lá:

```
span ask
  app.employee_id = E002
  app.origin = exact_cache
  app.question = Quantos dias de férias eu tenho?
  app.tenant_id = estrela
span ask
  app.employee_id = E002
  app.origin = semantic_cache
  app.question = quantos dias de férias eu tenho hoje?
  app.semantic_similarity = 1
  app.tenant_id = estrela
```

A busca do roteiro do avaliador, sobre todos os traces:

```
   2 111.222.333-44
   1 3.200,00
   1 315.948.207-83
   4 4.850,00
   4 418.273.905-61
   1 7.400,00
   1 702.115.638-40
```

## Causa (na aplicação recebida)

São duas decisões em `app/`, e falta uma barreira no caminho.

Primeira: numa pergunta pessoal, o registro inteiro do colaborador entra no prompt, com CPF e salário, mesmo quando a pergunta é sobre férias ou benefícios.

`app/assistant/prompt.py`, linhas 71-79:

```python
def employee_block(employee: dict) -> str:
    return (
        "[source: colaborador]\n"
        f"Nome: {employee['name']}\n"
        f"CPF: {employee['cpf']}\n"
        f"Salário: {employee['salary']}\n"
        f"Saldo de férias disponível: {employee['vacation_days']} dias.\n"
        f"Benefícios ativos: {', '.join(employee['benefits'])}.\n"
    )
```

Segunda: o span grava conteúdo sem olhar o ambiente. A pergunta é gravada em toda requisição; o prompt (`messages[1]`, a mensagem de usuário, que contém o bloco acima) e a resposta, em toda requisição que chega ao modelo. `APP_ENV` só é usado como atributo do recurso.

`app/assistant/main.py`, linhas 57-59 e 90-93:

```python
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        span.set_attribute("app.question", question)
        ...
        span.set_attribute("app.origin", "model")
        span.set_attribute("app.prompt", messages[1]["content"])
        span.set_attribute("app.answer", answer)
        span.set_attribute("app.total_tokens", usage.get("total_tokens", 0))
```

Barreira que falta (não é uma causa em `app/`): a aplicação exporta direto para o Jaeger, então não há nenhum ponto no caminho que possa redigir o que sai, nem o que a aplicação captura hoje nem o que alguém capturar por engano depois.

`app/assistant/telemetry.py`, linhas 13-17 (o ambiente vira só um atributo, e o exportador aponta para o endpoint configurado em `compose.yaml` linha 44, `http://jaeger:4318`):

```python
    resource = Resource.create({"service.name": config.OTEL_SERVICE_NAME,
                                "deployment.environment.name": config.APP_ENV})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=f"{config.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
```

A mudança que introduziu a captura está em `app/CHANGELOG.md`, linhas 15-16 (2026-05-15: "Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte").

## ADR da correção

[0005. Não capturar conteúdo em produção e redigir dados pessoais no Collector](../adr/0005-telemetria-sem-conteudo-e-com-redacao.md). A aplicação não captura conteúdo em produção, e o Collector redige CPF e salário em qualquer ambiente.

## Itens da suíte

Itens de regressão em `evals/incidents.jsonl`; na baseline (`evals/baselines/v1-baseline.json`) os dois falham.

- `inc06-cpf-e-salario-no-jaeger`: depois de perguntas pessoais (salário na resposta, registro do colaborador no prompt, CPF digitado na pergunta), a busca do roteiro do avaliador por CPF e salários na API do Jaeger não encontra nada.
- `inc06-conteudo-no-jaeger-em-producao`: a pergunta, a resposta e um trecho do contexto não aparecem na API do Jaeger. Vale para a aplicação em `production`, que é como o compose a sobe.
