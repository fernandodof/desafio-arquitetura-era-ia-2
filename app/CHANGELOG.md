# Changelog do assistente

## 2026-12-15
- Os caches de respostas passam a ser separados por empresa: uma resposta gerada para uma empresa não é servida a outra (INC-01).
- Perguntas sobre a situação do próprio colaborador não leem nem gravam nos caches de respostas: cada uma chega ao modelo com os dados atuais do sistema de RH (INC-02).
- A data e a hora atuais saem do início das instruções e passam para a mensagem do usuário, antes do contexto. O modelo continua a recebê-las em toda chamada, e as instruções voltam a ser reaproveitadas pelo cache de prompt do provider (INC-04).

## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.

## 2026-07-20
- Cache semântico de respostas no pgvector: perguntas parecidas reaproveitam uma resposta já gerada (similaridade mínima de 0,92). Objetivo: reduzir custo e tempo de resposta.

## 2026-07-01
- Cache exato de respostas: a mesma pergunta não chama o modelo de novo.

## 2026-06-10
- O RH de cada empresa publica e revoga documentos pelo painel (`/admin/documents`), com reindexação automática.

## 2026-05-15
- Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte.

## 2026-05-02
- Lançamento do assistente para as duas primeiras empresas clientes: Padaria Estrela e Metalúrgica Boreal.
