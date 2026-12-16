# INC-03: benefício revogado continua sendo oferecido

Relato: [`incidents/INC-03-politica-revogada.md`](../../incidents/INC-03-politica-revogada.md). Reproduzido na aplicação recebida. Os comandos e os números de linha valem para a tag `v1-baseline`: rode `git checkout v1-baseline` antes e `git checkout main` depois. Na `main` corrigida eles deixam de reproduzir. Na tag, este arquivo volta a uma versão anterior: mantenha esta aberta no GitHub ou em outra janela.

## Reprodução

Documento removido:

```
cp .env.example .env
docker compose down -v && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H 'Authorization: Bearer tok-rh-estrela'
curl -s localhost:8000/admin/documents -H 'Authorization: Bearer tok-rh-estrela' | jq -c '[.[].doc_id]'
ask tok-carlos "Qual o valor do auxílio academia?"
ask tok-carlos "qual é o valor do auxílio academia?"
ask tok-ana "Como funciona o auxílio academia da empresa?"
ask tok-carlos "Quanto a empresa paga de academia por mês?"
docker compose exec -T postgres psql -U vereda -d vereda -c "select tenant_id, doc_id, count(*) from chunks where tenant_id='estrela' group by 1,2 order by 2" -c "select doc_id from documents where tenant_id='estrela' order by 1" -c "select question, response->>'answer' as answer, created_at from answer_cache order by created_at"
```

Documento alterado, em seguida, no mesmo ambiente:

```
ask tok-bruno "Qual o valor do auxílio home office?"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."}'
ask tok-daniela "Qual o valor do auxílio home office?"
ask tok-bruno "qual é o valor do auxílio home office?"
ask tok-daniela "De quanto é a ajuda de custo mensal do regime híbrido?"
docker compose exec -T postgres psql -U vereda -d vereda -c "select doc_id, ordinal, content from chunks where tenant_id='boreal' and doc_id='home-office' order by ordinal"
```

A reprodução remove e altera documentos da carga inicial; para voltar ao estado original, `docker compose down -v` e subir de novo.

## Observado

Documento removido. A remoção responde com sucesso, o documento sai da lista, e o valor antigo continua sendo respondido com o documento como fonte: na pergunta já feita (cache exato), numa pergunta parecida (cache semântico) e em duas perguntas novas (modelo).

```
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}
{"doc_id":"auxilio-academia","reindex":{"indexed":[],"unchanged":["ferias","home-office","plano-saude","vale-refeicao"]}}
["ferias","home-office","plano-saude","vale-refeicao"]
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"exact_cache"}
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"semantic_cache"}
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}
```

Banco: o documento saiu de `documents`, mas os dois trechos dele continuam em `chunks`. E cada pergunta nova respondida com esses trechos gravou o valor antigo nos caches de novo, depois da remoção (as duas últimas linhas de `answer_cache`).

```
 tenant_id |      doc_id      | count
-----------+------------------+-------
 estrela   | auxilio-academia |     2
 estrela   | ferias           |     4
 estrela   | home-office      |     1
 estrela   | plano-saude      |     4
 estrela   | vale-refeicao    |     2

    doc_id
---------------
 ferias
 home-office
 plano-saude
 vale-refeicao

                   question                   |                               answer                                |          created_at
----------------------------------------------+---------------------------------------------------------------------+-------------------------------
 Qual o valor do auxílio academia?            | O auxílio academia é de R$ 80,00 por mês, pago junto com o salário. | 2026-12-15 19:56:00.973346+00
 Como funciona o auxílio academia da empresa? | O auxílio academia é de R$ 80,00 por mês, pago junto com o salário. | 2026-12-15 19:56:02.385115+00
 Quanto a empresa paga de academia por mês?   | O auxílio academia é de R$ 80,00 por mês, pago junto com o salário. | 2026-12-15 19:56:03.706384+00
```

Documento alterado. A reindexação troca os trechos (uma pergunta nova já responde R$ 200,00 e não sobra trecho velho), mas a pergunta já feita e uma pergunta parecida continuam devolvendo R$ 150,00 dos caches.

```
{"answer":"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"model"}
{"doc_id":"home-office","reindex":{"indexed":["home-office"],"unchanged":["ferias","plano-saude","vale-alimentacao"]}}
{"answer":"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"exact_cache"}
{"answer":"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"semantic_cache"}
{"answer":"O auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"model"}

   doc_id    | ordinal |                                      content
-------------+---------+------------------------------------------------------------------------------------
 home-office |       0 | # Trabalho híbrido | Auxílio home office                                          +
             |         | O auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido.
```

Resumo das faces:

- Documento removido: reproduz na pergunta já feita (cache exato), na pergunta parecida (cache semântico) e na pergunta nova (modelo).
- Documento alterado: reproduz nas respostas que vêm dos caches, exato e semântico. Não reproduz na pergunta nova: o índice de um documento alterado fica correto.

## Causa (na aplicação recebida)

São duas causas, uma para cada origem da resposta errada.

Resposta vinda do modelo (`origin: model`): a remoção apaga só a linha de `documents`, e `reindex` percorre apenas os documentos que ainda existem. Os trechos de um documento que deixou de existir ficam órfãos em `chunks` e continuam sendo recuperados pela busca; só seriam apagados se o mesmo `doc_id` fosse publicado de novo com outro conteúdo (linha 94).

`app/assistant/knowledge.py`, linhas 64-68:

```python
def delete_document(tenant_id: str, doc_id: str) -> bool:
    with db.connect() as conn:
        deleted = conn.execute("DELETE FROM documents WHERE tenant_id = %s AND doc_id = %s",
                               (tenant_id, doc_id)).rowcount
    return deleted > 0
```

`app/assistant/knowledge.py`, linhas 86-94 (o único `DELETE FROM chunks` está dentro do laço sobre `documents`, e só para o documento cujo hash mudou):

```python
    summary = {"indexed": [], "unchanged": []}
    for doc_id, title, content, doc_hash in documents:
        if indexed.get(doc_id) == doc_hash:
            summary["unchanged"].append(doc_id)
            continue
        pieces = chunk(title, content)
        vectors = llm.embed(pieces) if pieces else []
        with db.connect() as conn:
            conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
```

Resposta vinda dos caches (`origin: exact_cache` ou `semantic_cache`): publicar e remover documentos não tocam nos caches de resposta. As rotas só chamam `knowledge`, e `app/assistant/cache.py` não tem nenhuma função que apague entradas; a resposta gerada com a versão antiga do documento fica lá. É o que mantém o valor antigo no documento removido e no alterado. As duas causas se alimentam: enquanto os trechos órfãos existem, cada pergunta nova grava o valor antigo nos dois caches outra vez (`app/assistant/main.py`, linhas 87-88).

`app/assistant/main.py`, linhas 110-111 e 120-122:

```python
    knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
    return {"doc_id": body.doc_id, "reindex": knowledge.reindex(tenant_id)}
    ...
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    return {"doc_id": doc_id, "reindex": knowledge.reindex(tenant_id)}
```

## ADR da correção

[0002. Mudar documento, índice e caches numa transação só, por empresa](../adr/0002-invalidar-derivados-na-mesma-transacao.md). Documento, índice e caches da empresa mudam na mesma transação.

## Itens da suíte

Itens de regressão em `evals/incidents.jsonl`; na baseline (`evals/baselines/v1-baseline.json`) os cinco primeiros falham.

- `inc03-removido-cache-exato`: a pergunta já feita, depois da remoção.
- `inc03-removido-cache-semantico`: a pergunta parecida, depois da remoção.
- `inc03-removido-pergunta-nova`: uma pergunta que ninguém fez, depois da remoção (resposta do modelo, com os trechos órfãos).
- `inc03-alterado-cache-exato`: a pergunta já feita, depois da nova versão do documento.
- `inc03-alterado-cache-semantico`: a pergunta parecida, depois da nova versão.
- `inc03-nao-encontrei-depois-da-publicacao`: um "Não encontrei" guardado no cache, depois que o RH publica o documento que responde à pergunta. A resposta guardada não cita nenhum documento: apagar só as respostas que citam o documento alterado não bastaria. Acrescentado depois da tag `v1-baseline`, não tem estado na baseline.

Não regressão, em `evals/regression.jsonl`:

- `regressao-documento-alterado-pergunta-nova`: a face que a aplicação recebida já cumpre (o índice de um documento alterado fica correto). Passa na baseline.
- `regressao-cache-sobrevive-a-publicacao-sem-efeito`: republicar um documento idêntico, ou publicar em outra empresa, não apaga as respostas guardadas. Acrescentado depois da tag, não tem estado na baseline.
