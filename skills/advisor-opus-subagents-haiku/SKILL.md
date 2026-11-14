---
name: advisor-opus-subagents-haiku
description: Orquestra tarefas em três camadas de modelo — o Claude da sessão como orquestrador, um subagente Opus como advisor (conselheiro estratégico) e subagentes Haiku como executores baratos em paralelo. Use esta skill sempre que o usuário pedir "advisor opus", "subagentes haiku", "modo advisor", "orquestrar com subagentes", "dividir a tarefa entre modelos", "usar Haiku para o trabalho pesado" ou quiser reduzir custo/tempo em tarefas grandes e paralelizáveis (varrer muitos arquivos, processar lotes de documentos ou planilhas, pesquisas amplas, revisões em massa, migrações repetitivas), mesmo que não cite os nomes dos modelos. Não use para tarefas pequenas, de um passo só, que o próprio Claude resolve diretamente.
---

# Advisor Opus + Subagentes Haiku

Padrão de orquestração em três camadas. A ideia é gastar inteligência cara só onde ela muda o resultado, e volume barato onde o trabalho é mecânico.

| Papel | Quem | Faz | Não faz |
|---|---|---|---|
| **Orquestrador** | Você (o Claude da sessão) | Entende o pedido, decompõe, delega, verifica, integra e responde ao usuário | Terceirizar a responsabilidade pelo resultado final |
| **Advisor** | Subagente `model: "opus"` | Opina sobre plano, trade-offs, riscos e revisão crítica — devolve conselho curto | Executar a tarefa, editar arquivos, rodar lotes |
| **Executores** | Subagentes `model: "haiku"` | Trabalho bem delimitado e paralelizável: ler, extrair, classificar, buscar, transformar | Decidir arquitetura, julgar ambiguidade, falar com o usuário |

Invocar esta skill conta como pedido explícito do usuário para usar subagentes.

## Fluxo

### 1. Triagem — vale a pena orquestrar?

Orquestre quando a tarefa tem **partes independentes** (N arquivos, N documentos, N perguntas de pesquisa) ou uma **decisão difícil** que se beneficia de segunda opinião. Se a tarefa cabe em poucos passos seus, faça direto e diga ao usuário que a orquestração não compensava: cada subagente começa do zero e reconstruir contexto custa mais do que parece.

### 2. Consultar o advisor (Opus) — poucas vezes, nos pontos certos

Chame o advisor em no máximo três momentos:

1. **Antes de executar**, quando o plano tem mais de um caminho razoável ou o erro é caro.
2. **Quando travar**: resultados dos executores se contradizem, ou uma abordagem falhou duas vezes.
3. **Antes de entregar**, para revisão crítica de resultados de alto impacto.

Pule o advisor quando o caminho é óbvio. Ele é o recurso mais caro do padrão; consultá-lo por reflexo anula a economia.

Use a ferramenta de subagentes com `model: "opus"` e peça resposta enxuta. O advisor não vê a conversa, então o briefing precisa ser autossuficiente:

```
Você é um advisor. Não execute a tarefa — apenas aconselhe.

Objetivo: <o que o usuário quer e para quê>
Contexto: <fatos já apurados, restrições, o que já foi tentado>
Plano atual: <passos propostos e divisão entre executores>
Dúvida: <a decisão específica que precisa de opinião>

Responda em até 200 palavras: (1) recomendação, (2) principais riscos,
(3) o que mudaria no plano. Seja direto; discorde se for o caso.
```

O conselho é insumo, não ordem. Se você tem evidência concreta que o contradiz (algo que leu ou testou), siga a evidência e registre a divergência.

### 3. Delegar aos executores (Haiku)

Haiku é rápido e barato, mas segue instruções ao pé da letra e não preenche lacunas. A qualidade do resultado depende quase toda do briefing. Cada briefing deve conter:

- **Uma tarefa só**, com escopo fechado (arquivos, intervalo, lote exatos).
- **Todo o contexto necessário** — caminhos absolutos, definições, critérios. O executor não vê a conversa.
- **Formato de saída fixo**, de preferência estruturado, para você consolidar sem reinterpretar.
- **O que fazer na dúvida**: marcar como `INCERTO` com o motivo, em vez de chutar.
- **Limites**: somente leitura, salvo quando a tarefa for edição mecânica com regra explícita.

```
Tarefa: <ação única e concreta>
Escopo: <lista exata de arquivos/itens>
Critérios: <regras de decisão, com 1–2 exemplos>
Saída (exatamente neste formato):
  item | resultado | evidência (trecho ou arquivo:linha) | confiança (ALTA/INCERTO)
Se algo não se encaixar nos critérios, marque INCERTO e explique em uma frase.
Não faça nada além do escopo.
```

Dispare os executores independentes **em paralelo, na mesma resposta**. Dimensione os lotes para que cada executor termine com folga (algo como 5–20 itens por agente, conforme o tamanho); prefira mais agentes com lotes menores a poucos agentes sobrecarregados.

Mantenha com você, não com o Haiku: decisões de desenho, interpretação de requisitos ambíguos, ações irreversíveis ou voltadas para fora (envios, exclusões, commits, publicações) e qualquer coisa cujo erro seja difícil de detectar depois.

### 4. Verificar e integrar

Resultado de subagente é evidência a conferir, não fato.

- Confira por amostragem os itens de confiança ALTA e **todos** os marcados INCERTO.
- Itens que envolvem valores, datas, base legal ou cálculos: revalide na fonte antes de usar.
- Se dois executores divergem, resolva você mesmo lendo a fonte; se continuar ambíguo, leve ao advisor.
- Lote que voltou ruim: corrija o briefing e reenvie apenas aquele lote; não repita tudo.

### 5. Entregar

Responda ao usuário com o resultado consolidado e, ao final, um resumo curto da orquestração:

```
Orquestração: N executores Haiku (o que cada grupo fez) · advisor Opus consultado X vez(es) (sobre o quê)
Verificado: <o que foi conferido e como>
Pendências: <itens INCERTO não resolvidos, se houver>
```

Relate com fidelidade: se algo não foi verificado ou um lote falhou, diga.

## Exemplo

Pedido: "Classifique as 120 notas fiscais desta pasta por CFOP e aponte as com alíquota divergente."

1. Triagem: 120 itens independentes → orquestrar.
2. Advisor (1 consulta): valida a regra de divergência e os casos-limite antes do disparo.
3. Executores: 8 Haiku em paralelo, 15 notas cada, saída `arquivo | CFOP | alíquota | divergente? | evidência | confiança`.
4. Verificação: reconferir todas as divergentes e as INCERTO, mais uma amostra das demais.
5. Entrega: tabela consolidada + resumo da orquestração.

## Quando o ambiente não permite

- **Sem escolha de modelo por subagente**: mantenha os papéis (um subagente advisor, vários executores) com o modelo disponível e avise o usuário de que a economia de custo não se aplica.
- **Sem subagentes**: execute os papéis em sequência você mesmo — plano, autocrítica no papel de advisor, execução em lotes, verificação — e avise.
- **Uso recorrente no Claude Code**: os papéis podem ser fixados como agentes do projeto em `.claude/agents/` (um arquivo com `model: opus` para o advisor e outro com `model: haiku` para o executor), para não repetir os briefings-base.
