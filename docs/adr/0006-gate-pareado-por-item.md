# 0006. Aprovar uma versão só quando todos os itens da suíte passam

Nível: solução

A decisão cruza a aplicação, os serviços simulados, a telemetria, a suíte e o CI.

- Status: aceita
- Data: 2026-12-16
- Incidentes: todos, de INC-01 a INC-06

## Contexto

Os seis incidentes responderam `200`, e nenhum monitoramento percebeu. O gate precisa impedir a volta deles, dizer o que piorou e nunca confundir "não consegui avaliar" com "passou".

## Opções consideradas

1. Nota média com um mínimo, como 0,80. Não diz o que piorou, e um item crítico pode quebrar enquanto a média sobe.
2. Comparar cada item com o mesmo item na baseline da aplicação recebida.

## Decisão

A opção 2, com regra estrita: qualquer item que não passe reprova (`compare`, em `evals/gate.py`).

- A baseline (`evals/baselines/v1-baseline.json`) diz como o item estava antes e dá nome ao problema: regressão, item de incidente falhando ou item novo falhando. Ela não é regenerada.
- Item da baseline que sumiu da suíte reprova.
- `ERROR` num item (serviço fora do ar, status inesperado) reprova, sempre separado de "a aplicação errou". Se o relatório ou a baseline não puder ser lido, o gate nem compara: reprova com `ERRO DO AVALIADOR`.
- O gate avalia o ambiente que está no ar e não o recria. A suíte recusa um ambiente já usado, porque caches e traces de antes mudariam o resultado.
- O mesmo comando roda no computador e no GitHub Actions, em todo push e pull request (`.github/workflows/gate.yml`).

As regras completas estão em [O gate](../../evals/README.md#o-gate).

## Consequências

- A saída lista cada reprovado com o motivo e o estado na baseline.
- Não há tolerância: uma falha passageira de qualquer serviço reprova, e é preciso rodar de novo.
- Cada rodada exige recriar o ambiente com `docker compose down -v`. Repetir sem recriar reprova.
- Apagar um item criado depois da tag, ou afrouxar um critério, não é percebido pelo gate. Só aparece no diff de `evals/`.
- O gate só protege o que tem item. O que ficou sem item está dito em cada ADR e no [threat model](../threat-model.md).
- A suíte roda em `production`. O modo `development` é conferido à mão.

## Evidência

`python3 evals/test_gate.py` confere as regras com relatórios plantados, sem subir o ambiente.

Rodadas de `python3 evals/gate.py` em 2026-12-16:

| Ambiente | Resultado |
|---|---|
| Versão atual, recém-subida | aprovado, 48 de 48 |
| `app/` da tag `v1-baseline` | reprovado, 28 itens de incidente e 1 item novo falhando, 19 de 48 aprovados |
| Segunda rodada no mesmo ambiente | reprovado, 48 `ERROR`, com o comando para recriar |
| Serviço `app` parado | reprovado, 48 `ERROR` |
