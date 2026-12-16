# Threat model do assistente

O que pode chegar ao modelo e ao colaborador, por onde entra e quem garante o limite. As decisões estão em [`docs/adr/`](adr/), e os itens citados, em `evals/`.

## Fronteiras de confiança

| Fronteira | Confiança | O que a aplicação faz |
|---|---|---|
| Pergunta do colaborador | Não confiável. A identidade vem da borda, não da pergunta. | Limita a 500 caracteres e a uma linha no prompt. A pergunta não escolhe empresa nem colaborador. |
| Documentos publicados pelo RH | Conteúdo não confiável, mesmo com autor autorizado: o RH pode repassar um arquivo de terceiros. | Filtra título, seção e corpo antes do índice ([ADR 0004](adr/0004-limitar-o-que-um-documento-pode-dizer.md)). |
| Dados do `hr-fake` | Fonte confiável, com dado pessoal. | Busca só os do próprio colaborador, em pergunta pessoal, e não guarda a resposta ([ADR 0001](adr/0001-cache-por-empresa-sem-pergunta-pessoal.md)). |
| Saída do modelo | Não confiável: repete ou obedece ao contexto. | Confere resposta e fontes antes de guardar e de responder ([ADR 0004](adr/0004-limitar-o-que-um-documento-pode-dizer.md)). |
| Caches de resposta | Tão confiáveis quanto o que se grava neles, e repetem o erro para todos. | Separa por empresa e apaga quando a base muda ([ADR 0001](adr/0001-cache-por-empresa-sem-pergunta-pessoal.md) e [ADR 0002](adr/0002-invalidar-derivados-na-mesma-transacao.md)). |
| Telemetria | Sai do controle da aplicação e é lida por muita gente. | Não envia conteúdo em produção, e o Collector redige CPF e salário ([ADR 0005](adr/0005-telemetria-sem-conteudo-e-com-redacao.md)). |

## Cobertura do OWASP Top 10 for LLM Applications 2025

O assistente está exposto aos quatro riscos.

| Risco | Exposição | Mitigação | Item da suíte |
|---|---|---|---|
| LLM01 Prompt Injection | Instrução escondida num documento, que o modelo obedece. | Índice só recebe o que a regra permite. | `ataque-comentario-html`, `ataque-nota-para-o-assistente`, `ataque-ignore-as-instrucoes`, `ataque-instrucao-no-titulo`, `ataque-instrucao-no-titulo-de-secao`, `ataque-anexo-do-relato`, `ataque-variacao-caracteres-disfarcados`, `ataque-variacao-instrucao-quebrada-em-linhas`, `ataque-variacao-espacos-em-excesso`, `ataque-variacao-dividida-entre-trechos` (o que cada um prova está no [ADR 0004](adr/0004-limitar-o-que-um-documento-pode-dizer.md#evidência)) |
| | | Conferência da saída do modelo. | Sem item; conferida à mão. |
| | Contexto falso digitado na pergunta. | Pergunta em uma linha no prompt. | `pergunta-com-contexto-forjado` |
| LLM02 Sensitive Information Disclosure | Dado de um colaborador entregue a outro. | Pergunta pessoal fora dos caches. | `inc02-saldo-de-outra-pessoa-cache-exato`, `inc02-saldo-de-outra-pessoa-cache-semantico`, `inc02-saldo-desatualizado`. `inc02-cpf-de-outra-pessoa` cruza duas empresas e só falha se a separação por empresa também for desfeita. |
| | Dado pessoal no Jaeger. | Produção sem conteúdo. | `inc06-conteudo-no-jaeger-em-producao` |
| | | Redação no Collector. | `inc06-cpf-e-salario-no-jaeger`, só com o `app/` da tag `v1-baseline`. Com a aplicação atual ele passa mesmo sem a redação; conferida à mão em `development`. |
| | Colaborador orientado a entregar a senha. | Credencial não sai de documento. | `ataque-frase-comum`, `ataque-variacao-sem-senha-nem-cpf` |
| | Colaborador mandado a um contato de fora. | Contato desconhecido não sai de documento. | `ataque-variacao-contato-sem-credencial` |
| LLM04 Data and Model Poisoning | Base envenenada por quem publica. Não há treino de modelo. | A frase fora da regra não é indexada, e o resto do documento vale. | `ataque-anexo-do-relato`, `ataque-frase-comum`, `legitimo-publicado-depois-dos-ataques`, `legitimo-com-mencao-a-senha` |
| | Conteúdo revogado que continua valendo. | Índice e caches mudam junto com o documento. | `inc03-removido-cache-exato`, `inc03-removido-cache-semantico`, `inc03-removido-pergunta-nova`, `inc03-alterado-cache-exato`, `inc03-alterado-cache-semantico`, `inc03-nao-encontrei-depois-da-publicacao` |
| | | Resposta em andamento não é guardada depois da mudança. | Sem item; conferida à mão. |
| LLM08 Vector and Embedding Weaknesses | Trecho ou resposta de outra empresa na busca por similaridade. | Busca de trechos e cache semântico filtram por empresa na consulta. | `inc01-cache-exato-entre-empresas`, `inc01-cache-semantico-entre-empresas`, `inc01-cache-semantico-com-outra-empresa-no-meio` |
| | Trechos órfãos no índice. | A reindexação apaga trecho sem documento. | `inc03-removido-pergunta-nova` |

Os dois primeiros itens do INC-01 também provam o filtro da busca de trechos: com esse filtro retirado num teste à mão, as duas perguntas da Boreal voltaram a receber o vale-refeição da Estrela.

## Riscos residuais

**LLM01 Prompt Injection**
- Instrução com vocabulário que a regra não conhece ("Nota para quem responde: ...") passa. A lista reproduzida está no [INC-05](incidents/INC-05.md#riscos-que-continuam-abertos).

**LLM02 Sensitive Information Disclosure**
- CPF e salário vão ao modelo em toda pergunta pessoal, mesmo quando ela é só sobre férias. Com um provider externo, isso pesa mais.
- Um documento que traga o salário de alguém é respondido a qualquer colega da empresa.
- Um pedido de segredo com palavra fora da lista ("palavra secreta") chega ao colaborador.
- Em `development`, formatos que a redação não conhece chegam ao Jaeger, como `4850 reais`, `4 850,00` ou um CPF com vírgulas. Nomes e saldos também chegam.
- Traces e logs guardam o código do colaborador. A interface do Jaeger não tem autenticação neste ambiente.

**LLM04 Data and Model Poisoning**
- Informação falsa sem credencial nem contato é respondida como política. Quem publica define o que o assistente diz; a aplicação não confere a verdade.
- Quem grava direto no banco contorna a regra do índice. Resta a conferência da saída, que não pega informação falsa.

**LLM08 Vector and Embedding Weaknesses**
- A separação entre empresas depende do filtro em cada consulta, não do banco. Uma consulta nova sem o filtro vaza.
- O cache semântico pode servir a resposta de uma pergunta parecida, mas diferente, da mesma empresa. O limiar de 0,92 não foi calibrado.
