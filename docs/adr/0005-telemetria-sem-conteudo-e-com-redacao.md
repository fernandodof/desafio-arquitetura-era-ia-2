# 0005. Não capturar conteúdo em produção e redigir dados pessoais no Collector

Nível: corporativa

A regra vale para qualquer sistema que exporte traces. A redação no Collector não depende do nome do serviço: outro sistema que passe por ele recebe a mesma proteção.

- Status: aceita
- Data: 2026-12-15
- Incidente: [INC-06](../incidents/INC-06.md)

## Contexto

A auditoria achou CPF e salário de colaboradores no Jaeger de produção, aberto a toda a engenharia. A aplicação gravava pergunta, prompt e resposta em todo ambiente e exportava direto para o Jaeger. O suporte, por sua vez, precisa ver o que o assistente recebeu para investigar reclamações.

## Opções consideradas

1. Redigir só na aplicação. Não protege do que alguém capturar por engano amanhã.
2. Redigir só no Collector. A redação reconhece padrões, e o conteúdo inteiro das conversas continuaria em produção.
3. As duas camadas: a aplicação decide o que capturar, e o Collector é a última barreira.

## Decisão

A opção 3.

- **Captura.** Uma configuração só, `APP_ENV`, lida em `CAPTURE_CONTENT` (`app/assistant/telemetry.py`). Em `development`, o trace leva a pergunta, as mensagens enviadas ao modelo e a resposta. Com qualquer outro valor, mesmo digitado errado, não leva conteúdo. O padrão do `compose.yaml` é `production`.
- **Redação.** Em qualquer ambiente, `otel/collector.yaml` troca CPF e salário por uma marca antes de exportar. Se a redação falha, o lote é descartado (está configurado assim; essa falha não foi provocada em teste).
- **Caminho único.** O Jaeger fica na rede `telemetry`, que a aplicação não alcança. Só o Collector exporta para ele.
- **Identificação.** O span raiz mantém `app.employee_id`, o código do colaborador (`E001`). Sem conteúdo em produção, é por ele, pela empresa e pelo horário que o suporte encontra o trace de uma reclamação. Em produção, o código sozinho não diz quem é a pessoa a quem não tem acesso ao sistema de RH. Em `development`, o nome aparece no mesmo trace.

## Consequências

- Em produção o suporte vê etapas, tempos, tokens, documentos buscados e origem da resposta, mas não o texto. Para ver as mensagens, precisa repetir a pergunta em `development`.
- `app.employee_id` continua sendo um dado pessoal indireto: com acesso ao sistema de RH, liga o trace à pessoa. O trace também mostra que a pergunta era pessoal e quais documentos foram buscados.
- A redação só conhece os formatos previstos. Cobre o CPF com pontos, espaços, hifens ou barra, ou sem separador, e o salário com separador de milhar ou centavos, com `R$`, ou depois da palavra "salário". Em `development`, continuam passando um número solto (`4850 reais`), o milhar separado por espaço (`4 850,00`), o valor por extenso e o CPF com vírgulas, assim como nomes e saldos. Por isso não convém usar esse ambiente com dados reais. Os limites estão no começo de `otel/collector.yaml`.
- A redação também troca números que não são dinheiro nem CPF, como `1.200 colaboradores` ou parte de um endereço IP.
- Valores abaixo de R$ 1.000,00 ficam legíveis de propósito: são os benefícios dos documentos.
- Erros são gravados no trace com a mensagem da exceção, em qualquer ambiente. No erro testado não havia conteúdo da pergunta, mas nada na aplicação garante isso para todos.
- O Collector é mais um serviço para operar. Com ele parado a aplicação responde normalmente, e os traces do período podem se perder.
- A política cobre o trace, não o prompt: CPF e salário continuam indo ao modelo em toda pergunta pessoal.

## Evidência

Itens da suíte, em `evals/incidents.jsonl`: `inc06-cpf-e-salario-no-jaeger` e `inc06-conteudo-no-jaeger-em-producao`.

Com o `app/` da tag `v1-baseline` e o Collector atual, o primeiro passa e o segundo falha: a redação está no Collector, e a captura, na aplicação.

O primeiro só prova a redação nessa combinação. Com a aplicação atual, que não captura conteúdo em produção, os dois passam mesmo com a redação desligada. Quem mudar `otel/collector.yaml` precisa conferir à mão em `development`.

Sem item na suíte, conferido à mão em 2026-12-16: em `development`, as mensagens aparecem com data e hora e com valores como R$ 35,00, e CPF e salário, redigidos, inclusive digitados na pergunta como `418 273 905 61` e `4850.00`; a busca do roteiro do avaliador dá zero nos dois ambientes; o contêiner da aplicação não resolve o nome `jaeger`.
