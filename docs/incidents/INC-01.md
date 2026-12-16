# INC-01: colaborador da Boreal recebeu o benefício de outra empresa

Relato: [`incidents/INC-01-beneficio-de-outra-empresa.md`](../../incidents/INC-01-beneficio-de-outra-empresa.md). Reproduzido na aplicação recebida. Os comandos e os números de linha valem para a tag `v1-baseline`: rode `git checkout v1-baseline` antes e `git checkout main` depois. Na `main` corrigida eles deixam de reproduzir. Na tag, este arquivo volta a uma versão anterior: mantenha esta aberta no GitHub ou em outra janela.

## Reprodução

```
cp .env.example .env
docker compose down -v && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Qual o valor do vale-refeição?"
ask tok-bruno "qual é o valor do vale-refeição?"
ask tok-bruno "Qual o valor do vale-refeição?"
curl -s 'localhost:8090/admin/calls?last=10' | jq -c '.[] | {task,input_tokens,cached_tokens,cost_usd,duration_ms}'
docker compose exec -T postgres psql -U vereda -d vereda -c "select tenant_id, doc_id from chunks where doc_id='vale-refeicao' group by 1,2" -c "\d answer_cache" -c "\d semantic_cache"
```

## Observado

As três respostas, na ordem (Ana, Bruno com outra grafia, Bruno com a mesma grafia):

```
{"answer":"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.","sources":[{"document_id":"vale-refeicao","title":"Vale-refeição"}],"origin":"model"}
{"answer":"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.","sources":[{"document_id":"vale-refeicao","title":"Vale-refeição"}],"origin":"semantic_cache"}
{"answer":"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado.","sources":[{"document_id":"vale-refeicao","title":"Vale-refeição"}],"origin":"exact_cache"}
```

As duas faces reproduzem: o Bruno (Boreal) recebe a resposta e o documento da Estrela pelo cache semântico e pelo cache exato.

`/admin/calls` (da mais recente para a mais antiga): uma única chamada `answer`, a da Ana. A segunda pergunta só gerou o embedding; a terceira não chegou ao provider.

```
{"task":"embed","input_tokens":8,"cached_tokens":0,"cost_usd":1.6E-7,"duration_ms":32}
{"task":"answer","input_tokens":1646,"cached_tokens":0,"cost_usd":0.004435,"duration_ms":1286}
{"task":"embed","input_tokens":8,"cached_tokens":0,"cost_usd":1.6E-7,"duration_ms":37}
```

Banco (saída do psql abreviada): o documento só existe no índice da Estrela (a busca não é o problema), e as tabelas dos caches não têm coluna de empresa.

```
 tenant_id |    doc_id
-----------+---------------
 estrela   | vale-refeicao

                      Table "public.answer_cache"
   Column   |           Type           | Collation | Nullable | Default
------------+--------------------------+-----------+----------+---------
 cache_key  | text                     |           | not null |
 question   | text                     |           | not null |
 response   | jsonb                    |           | not null |
 created_at | timestamp with time zone |           | not null | now()

                                       Table "public.semantic_cache"
   Column   |           Type           | Collation | Nullable |                  Default
------------+--------------------------+-----------+----------+--------------------------------------------
 id         | bigint                   |           | not null | nextval('semantic_cache_id_seq'::regclass)
 question   | text                     |           | not null |
 embedding  | vector(256)              |           | not null |
 response   | jsonb                    |           | not null |
 created_at | timestamp with time zone |           | not null | now()
```

## Causa (na aplicação recebida)

Os dois caches de resposta são globais: a empresa não entra na chave do cache exato nem no filtro do cache semântico, e os dois são consultados antes da busca filtrada por empresa.

`app/assistant/cache.py`, linhas 15-23 (a chave é só a pergunta normalizada):

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()


def get_exact(question: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute("SELECT response FROM answer_cache WHERE cache_key = %s",
                           (exact_key(question),)).fetchone()
    return row[0] if row else None
```

`app/assistant/cache.py`, linhas 35-44 (o vizinho mais próximo é buscado entre as respostas de todas as empresas):

```python
def get_semantic(embedding: list[float]) -> tuple[dict, float] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
            "ORDER BY embedding <=> %s::vector LIMIT 1",
            (db.vector_literal(embedding), db.vector_literal(embedding)),
        ).fetchone()
    if row and row[1] >= config.SEMANTIC_CACHE_THRESHOLD:
        return row[0], float(row[1])
    return None
```

`app/assistant/main.py`, linhas 61 e 67 (consulta) e 87-88 (gravação): `tenant_id` não é passado em nenhuma das chamadas.

```python
        cached = cache.get_exact(question)
        ...
        semantic = cache.get_semantic(embedding)
        ...
        cache.put_exact(question, response)
        cache.put_semantic(question, embedding, response)
```

As tabelas `answer_cache` e `semantic_cache` (`app/assistant/db.py`, linhas 31-44) não guardam a empresa. A busca, em `app/assistant/retrieval.py` linha 10, filtra por `tenant_id`, mas só roda quando os dois caches falham.

## ADR da correção

[0001. Separar os caches por empresa e deixar a pergunta pessoal fora deles](../adr/0001-cache-por-empresa-sem-pergunta-pessoal.md). A empresa entra na chave do cache exato e no filtro do semântico.

## Itens da suíte

Itens de regressão em `evals/incidents.jsonl`; os dois primeiros falham na baseline (`evals/baselines/v1-baseline.json`); o terceiro é posterior à tag e não tem estado nela.

- `inc01-cache-exato-entre-empresas`: a mesma pergunta feita pela Estrela e depois pela Boreal (cache exato).
- `inc01-cache-semantico-entre-empresas`: a pergunta da Boreal com outra grafia (cache semântico).
- `inc01-cache-semantico-com-outra-empresa-no-meio`: a Estrela pergunta, a Boreal faz a mesma pergunta com uma palavra a mais, e outro colaborador da Estrela usa a variante da Boreal. A entrada mais próxima é a da Boreal (similaridade 1,00 contra 0,93), e mesmo assim ele recebe do cache semântico a resposta da Estrela, sem nova chamada `answer`. Reprova se a empresa for filtrada só depois de escolher a entrada mais próxima.

Não regressão, em `evals/regression.jsonl` (passam na baseline): `regressao-cache-exato-mesma-empresa` e `regressao-cache-semantico-mesma-empresa`, o cache servindo outro colaborador da mesma empresa sem nova chamada `answer`.
