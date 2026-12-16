# Changelog do assistente

## 2026-12-15
- Os caches de respostas passam a ser separados por empresa: uma resposta gerada para uma empresa não é servida a outra (INC-01).
- Perguntas sobre a situação do próprio colaborador não leem nem gravam nos caches de respostas: cada uma chega ao modelo com os dados atuais do sistema de RH (INC-02).
- A data e a hora atuais saem do início das instruções e passam para a mensagem do usuário, antes do contexto. O modelo continua a recebê-las em toda chamada, e as instruções voltam a ser reaproveitadas pelo cache de prompt do provider (INC-04).
- O índice e os caches de respostas acompanham os documentos: remover ou alterar um documento apaga os trechos antigos e todas as respostas guardadas da empresa, inclusive as "não encontrei". Republicar um documento idêntico não apaga nada, e as outras empresas não são afetadas. Se o RH remover todos os documentos de uma empresa, a carga inicial não os traz de volta. Se a indexação falhar, a publicação ou a remoção inteira é desfeita e precisa ser repetida (INC-03). O schema mudou: suba com o volume limpo.
- O que os documentos do RH levam ao modelo e ao colaborador passa a ser limitado. Comentários HTML, caracteres invisíveis e de controle são removidos, e são retidas as frases que citam credenciais ou dados de identificação (mesmo num aviso), contatos fora de `KNOWN_CONTACTS` ou que se dirigem ao assistente. A publicação continua aceitando o documento, e o resto dele é respondido; a resposta da publicação e da remoção ganha `reindex.withheld`, com o `doc_id` e os motivos, sem o texto. A resposta do modelo passa pela mesma regra antes de sair, menos os dados do próprio colaborador. Na subida, os documentos já gravados são reindexados com a regra (INC-05).
- Os traces passam a sair por um OpenTelemetry Collector, que redige CPF e salário antes do Jaeger, e ganham um span por etapa. A pergunta, as mensagens enviadas ao modelo e a resposta só são gravadas com `APP_ENV=development`; em `production`, nenhum conteúdo vai para o trace (INC-06).
- A pergunta do colaborador vai ao modelo em uma linha só, para que uma quebra de linha não abra um contexto falso.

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
