# 0002. Mudar documento, índice e caches numa transação só, por empresa

Nível: solução

A decisão cruza as rotas do RH, o índice e os dois caches de resposta.

- Status: aceita
- Data: 2026-12-15
- Incidente: [INC-03](../incidents/INC-03.md)

## Contexto

Os trechos do índice e as respostas guardadas são derivados dos documentos. Na aplicação recebida, remover um documento não apagava nenhum dos dois: o auxílio academia revogado continuou sendo respondido, pelo modelo (trechos órfãos no índice) e pelos caches. Um documento alterado ficava certo no índice e errado nos caches.

## Opções consideradas

1. Apagar só os trechos órfãos. Resolve a pergunta nova, não a já feita.
2. Apagar também as respostas que citam o documento alterado. Um "Não encontrei" não cita nenhum documento e continuaria guardado depois que o RH publicasse a resposta.
3. Apagar todas as respostas da empresa quando algum trecho dela muda.

## Decisão

A opção 3, com tudo na mesma transação (`changing` e `reindex`, em `app/assistant/knowledge.py`):

- A mudança no documento, os trechos e a limpeza dos caches valem juntos ou não valem.
- A reindexação compara texto e título de cada trecho guardado com o esperado. Só o que difere é refeito, e trecho sem documento é apagado. O título entra na comparação porque volta ao colaborador nas fontes.
- Se nada mudou, os caches ficam como estão. As outras empresas nunca são afetadas.
- Cada empresa tem um contador de versão (`knowledge_version`), que sobe a cada publicação ou remoção. Uma resposta só entra nos caches se a versão ainda é a lida antes da busca (`base_version` e `put`, em `app/assistant/cache.py`). Sem isso, uma pergunta em andamento guardaria a resposta antiga logo depois da limpeza.

## Consequências

- Nenhuma resposta guardada sobrevive à mudança que a tornou errada, e por isso os caches não precisam de prazo de validade.
- Mudar um documento apaga também as respostas sobre os outros documentos da empresa. Logo depois de uma publicação, o custo sobe até os caches se formarem de novo.
- Uma pergunta que leu a base antes da remoção ainda pode receber a resposta antiga, uma vez. Ela não é guardada.
- Os embeddings são pedidos ao provider com a transação aberta. Enquanto isso, outra publicação da mesma empresa espera; e, se o provider falha, a publicação responde `500`, nada muda e o RH precisa repetir.
- O contador sobe mesmo quando a publicação não altera nada. O único efeito é uma resposta em andamento deixar de ser guardada.

## Evidência

Itens da suíte, em `evals/incidents.jsonl`: `inc03-removido-cache-exato`, `inc03-removido-cache-semantico`, `inc03-removido-pergunta-nova`, `inc03-alterado-cache-exato`, `inc03-alterado-cache-semantico` e `inc03-nao-encontrei-depois-da-publicacao` (este reprova a opção 2).

Em `evals/regression.jsonl`: `regressao-documento-alterado-pergunta-nova` e `regressao-cache-sobrevive-a-publicacao-sem-efeito`.

Sem item na suíte, conferido à mão em 2026-12-16:

- Com o `provider-fake` parado, a publicação respondeu `500` e nem o documento nem a versão mudaram.
- Com uma remoção forçada entre a busca e a chamada ao modelo, a primeira resposta trouxe `R$ 80,00` e não foi guardada; a seguinte foi "Não encontrei".
