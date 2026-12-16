# 0003. Manter a mensagem de sistema constante e levar a data na mensagem do usuário

Nível: software

A decisão fica inteira na montagem das mensagens, em `app/assistant/prompt.py`.

- Status: aceita
- Data: 2026-12-15
- Incidente: [INC-04](../incidents/INC-04.md)

## Contexto

O provider cobra 10% do preço pela entrada que repete o começo de uma chamada recente, a partir de 1.024 tokens iguais. O manual do assistente, sozinho, passa disso. Desde 12/08 a data e a hora, com microssegundos, abriam a mensagem de sistema: nenhuma chamada tinha o mesmo começo da anterior, e o custo por dia foi de US$ 1,59 para US$ 5,43 sem nenhum erro.

O produto precisa da data e da hora em toda chamada, então retirá-las não é opção.

## Opções consideradas

1. Manter a data no começo das instruções, como estava. É a causa do incidente.
2. Pôr a data depois de tudo o que é fixo, na mensagem do usuário.

## Decisão

A opção 2. A mensagem de sistema é o manual, igual em toda chamada, de qualquer empresa. O que varia vai na mensagem do usuário, nesta ordem: pergunta, empresa, data e hora, contexto.

A data fica entre a pergunta e o `CONTEXT:`, linhas que o provider não usa como resposta. A pergunta é reduzida a uma linha, porque uma quebra de linha digitada pelo colaborador poderia abrir um `CONTEXT:` falso e fazer o modelo responder com ele.

## Consequências

- O manual volta a ser cobrado com desconto, e o prefixo é compartilhado entre as empresas.
- Quem puser algo variável na mensagem de sistema traz o incidente de volta, sem erro nenhum. O item da suíte reprova nesse caso.
- A primeira chamada depois de 5 minutos sem uso paga o preço cheio.
- O que vem depois do manual (pergunta, dados e trechos) não é reaproveitado.
- O modelo recebe a pergunta sem as quebras de linha originais.

## Evidência

Itens da suíte: `inc04-prefixo-no-cache-do-provider`, em `evals/incidents.jsonl`, e `pergunta-com-contexto-forjado`, em `evals/regression.jsonl`, que falha se a pergunta for ao prompt com as quebras de linha.

As mesmas duas perguntas do INC-04, uma logo depois da outra. Os números da versão recebida estão no documento do incidente; os da atual foram medidos em 2026-12-16, em ambiente limpo.

| Segunda chamada `answer` em `/admin/calls` | Recebida | Atual |
|---|---|---|
| Tokens de entrada | 1.643 | 1.642 |
| Tokens lidos do cache | 0 | 1.408 |
| Custo | US$ 0,0045175 | US$ 0,001347 |
| Duração | 1.368 ms | 808 ms |

Sem item na suíte: a presença da data. Ela aparece no trace em `development` (como conferir está em [Limites](../../evals/README.md#limites)) e foi conferida à mão em 2026-12-16.
