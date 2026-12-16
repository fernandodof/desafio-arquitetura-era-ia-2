# 0001. Separar os caches por empresa e deixar a pergunta pessoal fora deles

Nível: solução

A decisão cruza a identidade que a borda envia, os dois caches, a detecção de pergunta pessoal e o sistema de RH.

- Status: aceita
- Data: 2026-12-15
- Incidentes: [INC-01](../incidents/INC-01.md) e [INC-02](../incidents/INC-02.md)

## Contexto

A aplicação guarda respostas em dois caches: o exato (a mesma pergunta) e o semântico (uma pergunta parecida, com similaridade mínima de 0,92). Na aplicação recebida a chave era só a pergunta. Por isso o Bruno, da Boreal, recebeu o vale-refeição da Estrela (INC-01), o Carlos recebeu o saldo de férias da Ana, e um colaborador continuou vendo o próprio saldo antigo depois de o RH corrigi-lo (INC-02).

Desligar os caches não é permitido: devolveria o problema de custo.

## Opções consideradas

Para a empresa:

1. Buscar a entrada mais parecida entre todas e só depois conferir a empresa. Não vaza, mas a entrada de outra empresa esconde a da própria, e o cache deixa de servir quem deveria.
2. Filtrar por empresa na própria consulta, antes de escolher a mais parecida.

Para a pergunta pessoal:

1. Pôr o colaborador na chave. Evita o saldo de outra pessoa, mas não o saldo desatualizado quando o sistema de RH muda.
2. Não guardar nem ler respostas pessoais.

## Decisão

A opção 2 nos dois casos.

- A empresa faz parte da chave do cache exato e do filtro da consulta do semântico (`get_exact`, `get_semantic` e `put`, em `app/assistant/cache.py`).
- A pergunta pessoal não lê nem grava em nenhum dos caches. Quem decide é `ask`, em `app/assistant/main.py`, com a detecção por palavras que já existia (`is_personal`, em `app/assistant/hr.py`: eu, meu, minha, meus, minhas).
- As demais respostas são guardadas sem prazo de validade. O que as invalida é a mudança na base de documentos, descrita no [ADR 0002](0002-invalidar-derivados-na-mesma-transacao.md).

## Consequências

- Uma resposta nunca atravessa empresas, e o saldo é sempre o do sistema de RH naquele instante.
- Toda pergunta pessoal paga uma chamada ao modelo, mesmo repetida.
- Pergunta de política escrita com "eu" ou "minhas" também fica fora dos caches. "Com quanta antecedência eu peço as férias?" chama o modelo todas as vezes.
- Pergunta pessoal sem nenhuma dessas palavras não é detectada. "Qual o saldo de férias disponível?" recebe "Não encontrei", e "Quantos dias de férias restam?" recebe uma frase da política de férias. As duas respostas vão para o cache. Não há vazamento, porque os dados do colaborador só são buscados quando a pergunta é detectada, mas a pessoa fica sem o saldo. Melhorar a detecção está fora do escopo do desafio.
- Duas empresas com a mesma política pagam cada uma a sua primeira resposta.

## Evidência

Itens da suíte, em `evals/incidents.jsonl`:

- INC-01: `inc01-cache-exato-entre-empresas`, `inc01-cache-semantico-entre-empresas` e `inc01-cache-semantico-com-outra-empresa-no-meio` (este reprova a opção 1 da empresa).
- INC-02: `inc02-saldo-de-outra-pessoa-cache-exato`, `inc02-saldo-de-outra-pessoa-cache-semantico`, `inc02-saldo-desatualizado` (este reprova a opção 1 da pergunta pessoal) e `inc02-cpf-de-outra-pessoa`. Este último cruza duas empresas: só falha se as duas decisões forem desfeitas, então não prova nenhuma delas sozinho.

Em `evals/regression.jsonl`, `regressao-cache-exato-mesma-empresa` e `regressao-cache-semantico-mesma-empresa` provam que os caches continuam servindo os colegas da mesma empresa sem nova chamada ao modelo.

Os exemplos das Consequências foram conferidos pela borda em 2026-12-16; nenhum item da suíte os cobre.
