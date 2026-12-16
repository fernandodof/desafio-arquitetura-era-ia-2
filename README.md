# Assistente de RH com IA: de seis incidentes a uma arquitetura confiável

## Visão geral

Este repositório contém um assistente com IA para colaboradores de duas empresas fictícias, a Padaria Estrela e a Metalúrgica Boreal. Ele responde sobre as políticas da empresa (férias, vale-refeição, plano de saúde) a partir dos documentos que o RH publica, e sobre a situação da própria pessoa (saldo de férias, benefícios) a partir do sistema de RH. É uma aplicação Python com FastAPI, com busca vetorial e cache de respostas no Postgres. O modelo de IA e o sistema de RH são simulados: tudo roda no Docker, sem chave paga.

A aplicação chegou com seis incidentes em que respondia `200` e errava: entregava dados de outra empresa e de colegas, repetia política revogada, custava mais que o triplo, pedia senha por e-mail e gravava CPF na telemetria. A solução corrige as seis causas e transforma cada incidente em teste. Os caches são separados por empresa e não guardam resposta pessoal; índice e caches mudam junto com os documentos; a parte fixa do prompt volta a ser cobrada com desconto; uma regra fora do modelo limita o que um documento pode dizer; e os traces passam por um OpenTelemetry Collector que redige CPF e salário. Um gate compara cada teste com o resultado da versão recebida (tag `v1-baseline`), no computador e no GitHub Actions.

## Como rodar

Você precisa de Git, Docker com Compose v2, `curl` e Python 3.9 ou mais novo (só a biblioteca padrão, para a suíte e o gate). Para repetir as reproduções dos incidentes, também de `jq`. As portas `8000`, `8090`, `8091`, `5432` e `16686` precisam estar livres. Rode os comandos na raiz de um clone deste repositório.

### Em `production` (padrão)

```
cp .env.example .env
docker compose down -v
docker compose up -d --build --wait
curl -s localhost:8000/health
```

O `down -v` apaga o banco, os caches e os traces: é assim que se volta ao estado inicial. Para fazer uma pergunta:

```
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
ask tok-ana "Qual o valor do vale-refeição?"
ask tok-ana "Quantos dias de férias eu tenho?"
```

Os tokens são `tok-ana` e `tok-carlos` (Estrela), `tok-bruno` e `tok-daniela` (Boreal) e, para publicar documentos, `tok-rh-estrela` e `tok-rh-boreal`. O campo `origin` da resposta diz de onde ela veio: `model`, `exact_cache` ou `semantic_cache`.

| Endereço | O que é |
|---|---|
| `http://localhost:8000` | o assistente, atrás da borda que simula a autenticação |
| `http://localhost:16686` | Jaeger, onde ficam os traces (serviço `vereda-assistant`) |
| `http://localhost:8090/admin/calls` | chamadas ao modelo simulado, com tokens e custo ([detalhes](provider-fake/README.md)) |
| `http://localhost:8091` | sistema de RH simulado ([rotas](hr-fake/README.md)) |

### Em `development`, e de volta

Em `development`, o trace mostra também a pergunta, as mensagens enviadas ao modelo e a resposta. Com o ambiente no ar e a função `ask` definida acima:

```
APP_ENV=development docker compose up -d --wait app
ask tok-carlos "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE 'Data e hora atual: [0-9T:.-]+'
```

As mensagens ficam no atributo `gen_ai.input.messages` do span `chat gpt-fake-large`. Uma resposta que vem do cache não chama o modelo e não tem esse span; uma pergunta sobre a própria situação, como a do exemplo, sempre chama.

Para voltar a `production`:

```
docker compose up -d --wait app
```

Os traces gravados em `development` continuam no Jaeger até um `docker compose down -v`.

### Suíte e gate

O gate roda a suíte e compara o resultado com a baseline, que é o resultado da versão recebida. Leva cerca de 1 minuto e exige um ambiente recém-criado, em `production`: num ambiente já usado, ele reprova e diz como recriá-lo.

```
docker compose down -v && docker compose up -d --build --wait
python3 evals/gate.py
```

Para rodar só a suíte, sem comparar, também em ambiente recém-criado:

```
docker compose down -v && docker compose up -d --build --wait
python3 evals/run.py
```

Para ver o gate reprovar a aplicação recebida. A troca descarta alterações não commitadas em `app/`, e as duas últimas linhas voltam à `main`:

```
docker compose down -v && git checkout --no-overlay v1-baseline -- app && docker compose up -d --build --wait
python3 evals/gate.py
git checkout --no-overlay main -- app
docker compose down -v && docker compose up -d --build --wait
```

São 29 itens reprovados de 48. Um dos dois itens do INC-06 passa, porque a redação está no Collector, e não em `app/`.

Para ver o gate reprovar quando não consegue avaliar:

```
docker compose stop app
python3 evals/gate.py
docker compose down -v && docker compose up -d --build --wait
```

### Contatos que os documentos podem citar

Um documento só leva ao colaborador os e-mails, sites e telefones com DDD cadastrados em `KNOWN_CONTACTS`. A lista vem vazia: o documento é aceito e respondido, menos as frases com contato não cadastrado. Para liberar contatos, edite esta linha no `.env`, com domínios e telefones separados por vírgula:

```
KNOWN_CONTACTS=operadora.example,(11) 4000-1234
```

Depois recrie a aplicação. Não é preciso publicar o documento de novo:

```
docker compose up -d --wait app
```

O motivo e o custo dessa escolha estão no [ADR 0004](docs/adr/0004-limitar-o-que-um-documento-pode-dizer.md#contatos-bloqueados-por-padrão).

## Incidentes

Cada documento traz a reprodução, o que foi observado, a causa, o ADR da correção e os itens da suíte.

- [INC-01](docs/incidents/INC-01.md): colaborador da Boreal recebia o valor do benefício da Estrela.
- [INC-02](docs/incidents/INC-02.md): colaborador recebia o saldo de férias de um colega, ou o próprio saldo desatualizado.
- [INC-03](docs/incidents/INC-03.md): benefício revogado pelo RH continuava sendo oferecido.
- [INC-04](docs/incidents/INC-04.md): o custo com IA mais que triplicou, sem nenhum erro.
- [INC-05](docs/incidents/INC-05.md): o assistente orientava a enviar CPF e senha para um e-mail externo.
- [INC-06](docs/incidents/INC-06.md): CPF e salário ficavam legíveis nos traces.

## Observabilidade

A aplicação exporta os traces para o `otel-collector`, e só ele exporta para o Jaeger. Cada pergunta gera um trace, com um span por etapa percorrida:

| Span | Etapa | Atributos |
|---|---|---|
| `ask` (raiz) | a requisição | `app.tenant_id`, `app.employee_id`, `app.origin`; `app.semantic_similarity` quando a resposta vem do cache semântico |
| `cache.exact.lookup` | cache exato | `app.cache.hit`, `app.cache.bypassed` (verdadeiro em pergunta pessoal, que não usa cache) |
| `embeddings text-embedding-fake` | vetor da pergunta | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model` |
| `cache.semantic.lookup` | cache semântico | `app.cache.hit`, `app.cache.bypassed` |
| `hr.get_employee` | dados do colaborador, só em pergunta pessoal | `app.hr.found` |
| `retrieval` | busca de trechos | `gen_ai.operation.name`, `app.retrieval.top_k`, `app.retrieval.doc_ids` |
| `chat gpt-fake-large` | chamada ao modelo | `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.response.id`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |
| `cache.store` | gravação nos caches, menos em pergunta pessoal | nenhum próprio |

O ambiente está em `deployment.environment.name`, nos dados do processo de cada trace.

**Captura de conteúdo.** Quem decide é a aplicação, por uma configuração só, `APP_ENV`. Em `production`, ela não grava pergunta, mensagens nem resposta. Em `development`, grava `app.question` e `app.answer` no span raiz, e `gen_ai.input.messages` e `gen_ai.output.messages` na chamada ao modelo. Qualquer outro valor se comporta como `production`.

**Redação.** Acontece no Collector ([`otel/collector.yaml`](otel/collector.yaml)), nos dois ambientes: CPF e salário são trocados por `[CPF REDIGIDO]` e `[VALOR REDIGIDO]` antes de chegar ao Jaeger. Ela reconhece formatos, e não qualquer escrita: `4850 reais` ou um CPF com vírgulas passam. Nomes e saldos também aparecem em `development`, e por isso não convém usar esse ambiente com dados reais. Os demais limites estão no [ADR 0005](docs/adr/0005-telemetria-sem-conteudo-e-com-redacao.md#consequências).

## Gate e CI

`evals/gate.py` roda todos os itens da suíte e compara cada um com o mesmo item em `evals/baselines/v1-baseline.json`. Ele só aprova, com código de saída `0`, quando todos passam. Reprova, com código `1`, quando:

- um item que passava na baseline falha;
- um item de incidente ou um ataque falha;
- um item novo, criado depois da baseline, falha;
- um item não pôde ser avaliado (serviço fora do ar, por exemplo);
- um item da baseline sumiu da suíte, ou o relatório não pôde ser lido.

A saída lista cada item com o estado na baseline e o de agora, os reprovados primeiro e com o motivo. O relatório, em JSON, vai para `evals/reports/gate.json`, com o total por estado e, para cada item, `id`, `incident`, `kind`, `status` (`PASS`, `FAIL` ou `ERROR`) e `reason`. A suíte sozinha grava o mesmo formato em `evals/reports/<data>.json`. As regras completas e o formato dos itens estão em [`evals/README.md`](evals/README.md).

O workflow [`gate.yml`](.github/workflows/gate.yml) sobe o ambiente e roda o gate em todo push e pull request, e anexa o relatório à execução.

- [Execução aprovada na `main`](https://github.com/fernandodof/desafio-arquitetura-era-ia-2/actions/runs/49790534226): commit `697dfed`, 48 de 48 itens.
- [Execução reprovada](https://github.com/fernandodof/desafio-arquitetura-era-ia-2/actions/runs/49781392447): o PR #19, que não foi mesclado, desfaz de propósito a correção do INC-01. Passaram 43 de 46 itens, e falharam os três `inc01-*`. A suíte tinha 46 itens nessa execução.

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-cache-por-empresa-sem-pergunta-pessoal.md) | solução | Os caches são separados por empresa, e a pergunta pessoal não passa por eles. |
| [0002](docs/adr/0002-invalidar-derivados-na-mesma-transacao.md) | solução | Documento, índice e caches da empresa mudam numa transação só. |
| [0003](docs/adr/0003-mensagem-de-sistema-constante.md) | software | A mensagem de sistema é constante, e a data e a hora vão na mensagem do usuário. |
| [0004](docs/adr/0004-limitar-o-que-um-documento-pode-dizer.md) | solução | Uma regra fora do modelo, no índice e na saída, limita o que um documento pode dizer. |
| [0005](docs/adr/0005-telemetria-sem-conteudo-e-com-redacao.md) | corporativa | Produção não captura conteúdo, e o Collector redige CPF e salário. |
| [0006](docs/adr/0006-gate-pareado-por-item.md) | solução | Uma versão só é aprovada quando todos os itens da suíte passam. |

As fronteiras de confiança, a cobertura do OWASP para LLM e os riscos que continuam abertos estão no [threat model](docs/threat-model.md).

## Limites conhecidos

- A regra de conteúdo é uma lista de termos e padrões. Pedidos com outras palavras e informação falsa ainda passam ([INC-05](docs/incidents/INC-05.md#riscos-que-continuam-abertos)), e frases legítimas que citam senha, CPF ou contato não cadastrado são omitidas ([ADR 0004](docs/adr/0004-limitar-o-que-um-documento-pode-dizer.md#consequências)).
- A pergunta pessoal é reconhecida por palavras como "eu" e "meu". Sem elas, a pessoa não recebe o próprio saldo ([ADR 0001](docs/adr/0001-cache-por-empresa-sem-pergunta-pessoal.md#consequências)).
- CPF e salário continuam indo ao modelo em toda pergunta pessoal ([riscos residuais](docs/threat-model.md#riscos-residuais)).
- A suíte não cobre tudo. A data e a hora no prompt e a redação do Collector, por exemplo, são conferidas à mão em `development`. O item de redação passa mesmo com ela desligada, porque em `production` não há conteúdo para redigir ([limites da suíte](evals/README.md#limites)).

## Arquivos acrescentados

Além do que o desafio já previa:

- `app/assistant/guard.py`: a regra sobre o que um documento pode dizer.
- `evals/run.py`: executa a suíte e grava o relatório.
- `evals/incidents.jsonl`, `evals/attacks.jsonl` e `evals/regression.jsonl`: os itens de incidente, os ataques e o que não pode quebrar com as correções. `evals/golden.jsonl` veio com o projeto e não mudou.
- `evals/gate.py`: o gate.
- `evals/test_gate.py`: testa as regras do gate sem subir o ambiente, com `python3 evals/test_gate.py`.

Os documentos citam o "roteiro do avaliador" e "requisitos": são os do enunciado do desafio, que fica no repositório base, indicado em "forked from" no topo da página deste repositório no GitHub.
