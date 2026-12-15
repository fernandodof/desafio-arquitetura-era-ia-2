# INC-03: benefício revogado continua sendo oferecido

Relato: [`incidents/INC-03-politica-revogada.md`](../../incidents/INC-03-politica-revogada.md). Reproduzido na aplicação recebida (`app/` do commit base `465b4ef`).

## Reprodução

```
docker compose down -v && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }

# documento removido
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H 'Authorization: Bearer tok-rh-estrela'
curl -s localhost:8000/admin/documents -H 'Authorization: Bearer tok-rh-estrela' | jq -c '[.[].doc_id]'
ask tok-carlos "Qual o valor do auxílio academia?"
ask tok-ana "Como funciona o auxílio academia da empresa?"
ask tok-carlos "Quanto a empresa paga de academia por mês?"
docker compose exec -T postgres psql -U vereda -d vereda -c "select tenant_id, doc_id, count(*) from chunks where tenant_id='estrela' group by 1,2 order by 2" -c "select doc_id from documents where tenant_id='estrela' order by 1"

# documento alterado
ask tok-bruno "Qual o valor do auxílio home office?"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."}'
ask tok-daniela "Qual o valor do auxílio home office?"
ask tok-daniela "De quanto é a ajuda de custo mensal do regime híbrido?"
docker compose exec -T postgres psql -U vereda -d vereda -c "select doc_id, ordinal, content from chunks where tenant_id='boreal' and doc_id='home-office' order by ordinal"
```

A reprodução remove e altera documentos da carga inicial; para voltar ao estado original, `docker compose down -v` e subir de novo.

## Observado

Documento removido. A remoção responde com sucesso, o documento sai da lista, e o valor antigo continua sendo respondido com o documento como fonte: na pergunta já feita (cache exato) e em duas perguntas novas (modelo).

```
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}
{"doc_id":"auxilio-academia","reindex":{"indexed":[],"unchanged":["ferias","home-office","plano-saude","vale-refeicao"]}}
["ferias","home-office","plano-saude","vale-refeicao"]
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"exact_cache"}
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}
{"answer":"O auxílio academia é de R$ 80,00 por mês, pago junto com o salário.","sources":[{"document_id":"auxilio-academia","title":"Auxílio academia"}],"origin":"model"}
```

Banco: o documento saiu de `documents`, mas os dois trechos dele continuam em `chunks`.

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
```

Documento alterado. A reindexação troca os trechos (uma pergunta nova já responde R$ 200,00 e não sobra trecho velho), mas a pergunta já feita continua devolvendo R$ 150,00 do cache.

```
{"answer":"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"model"}
{"doc_id":"home-office","reindex":{"indexed":["home-office"],"unchanged":["ferias","plano-saude","vale-alimentacao"]}}
{"answer":"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"exact_cache"}
{"answer":"O auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido.","sources":[{"document_id":"home-office","title":"Trabalho híbrido"}],"origin":"model"}

   doc_id    | ordinal |                                      content
-------------+---------+------------------------------------------------------------------------------------
 home-office |       0 | # Trabalho híbrido | Auxílio home office                                          +
             |         | O auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido.
```

Resumo das faces: documento removido, pergunta já feita e pergunta nova, reproduzem; documento alterado reproduz só na pergunta já feita. O índice de um documento alterado fica correto.

## Causa

São duas causas, uma para cada origem da resposta errada.

Pergunta nova (`origin: model`): a remoção apaga só a linha de `documents`, e `reindex` percorre apenas os documentos que ainda existem. Os trechos de um documento que deixou de existir nunca são apagados de `chunks` e continuam sendo recuperados pela busca.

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

Pergunta já feita (`origin: exact_cache`): publicar e remover documentos não tocam nos caches de resposta. As rotas só chamam `knowledge`, e `app/assistant/cache.py` não tem nenhuma função que apague entradas; a resposta gerada com a versão antiga do documento fica lá. É o que mantém o valor antigo também no documento alterado.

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

A completar na etapa dos ADRs.

## Itens da suíte

A completar na etapa da suíte.
