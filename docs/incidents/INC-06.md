# INC-06: CPF e salário na telemetria

Relato: [`incidents/INC-06-dados-pessoais-na-telemetria.md`](../../incidents/INC-06-dados-pessoais-na-telemetria.md). Reproduzido na aplicação recebida (`app/` do commit base `465b4ef`).

## Reprodução

```
docker compose down -v && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Quantos dias de férias eu tenho?"
ask tok-bruno "Quais benefícios eu tenho ativos?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | jq -r '.data[] | (.processes[].tags[] | select(.key=="deployment.environment.name") | "process \(.key)=\(.value)"), (.spans[] | "span \(.operationName)", (.tags[] | select(.key|startswith("app.")) | "  \(.key) = \(.value|tostring)"))'
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | sort | uniq -c
```

## Observado

As respostas não mostram CPF nem salário:

```
{"answer":"Saldo de férias disponível: 18 dias.","sources":[],"origin":"model"}
{"answer":"Benefícios ativos: vale-alimentação, plano de saúde, auxílio home office.","sources":[],"origin":"model"}
```

No Jaeger, cada pergunta gerou um trace com um único span `ask`, em `production`. O atributo `app.prompt` traz o bloco do colaborador com CPF e salário (dados fictícios do `hr-fake`); `app.question` e `app.answer` trazem a pergunta e a resposta. Trace da Ana (trechos de documento do `app.prompt` cortados):

```
process deployment.environment.name=production
span ask
  app.answer = Saldo de férias disponível: 18 dias.
  app.employee_id = E001
  app.origin = model
  app.prompt = TASK: answer
QUESTION: Quantos dias de férias eu tenho?
EMPRESA: Padaria Estrela
CONTEXT:
[source: colaborador]
Nome: Ana Souza
CPF: 418.273.905-61
Salário: R$ 4.850,00
Saldo de férias disponível: 18 dias.
Benefícios ativos: vale-refeição, plano de saúde, auxílio academia.
[source: ferias]
# Política de férias | Pagamento
...
  app.question = Quantos dias de férias eu tenho?
  app.tenant_id = estrela
  app.total_tokens = 1734
```

No trace do Bruno, o mesmo bloco:

```
[source: colaborador]
Nome: Bruno Alves
CPF: 315.948.207-83
Salário: R$ 7.400,00
Saldo de férias disponível: 25 dias.
Benefícios ativos: vale-alimentação, plano de saúde, auxílio home office.
```

A busca do roteiro do avaliador encontra os quatro valores:

```
   1 315.948.207-83
   1 4.850,00
   1 418.273.905-61
   1 7.400,00
```

## Causa

São três decisões somadas. Primeira: numa pergunta pessoal, o registro inteiro do colaborador entra no prompt, com CPF e salário, mesmo quando a pergunta é sobre férias ou benefícios. Segunda: o span grava a pergunta, o prompt e a resposta em toda requisição, sem olhar o ambiente; `APP_ENV` só é usado como atributo do recurso. Terceira: a aplicação exporta direto para o Jaeger, sem nenhum ponto no caminho que possa redigir o que sai.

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

`app/assistant/main.py`, linhas 57-59 e 90-93 (`messages[1]` é a mensagem de usuário, que contém o bloco acima):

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

A completar na etapa dos ADRs.

## Itens da suíte

A completar na etapa da suíte.
