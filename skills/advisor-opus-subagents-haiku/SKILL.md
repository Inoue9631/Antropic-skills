---
name: advisor-opus-subagents-haiku
description: Usa o Claude de forma eficiente, atribuindo cada parte da tarefa ao modelo adequado e economizando tokens — o Claude da sessão orquestra, um subagente Opus atua como advisor apenas nas decisões difíceis, o Fable fica reservado para os raros problemas que o Opus não resolve e subagentes Haiku executam o trabalho mecânico em paralelo. Use esta skill sempre que o usuário pedir "advisor opus", "subagentes haiku", "usar o Fable", "modo eficiente", "economizar tokens", "gastar menos", "usar o modelo certo para cada tarefa", "dividir entre modelos" ou trouxer uma tarefa grande, repetitiva ou paralelizável (muitos arquivos, lotes de documentos ou planilhas, pesquisas amplas, revisões em massa), mesmo que não cite os nomes dos modelos. Não use para tarefas pequenas, de um passo só.
---

# Advisor Opus + Subagentes Haiku (+ Fable como último degrau)

Objetivo: entregar o mesmo resultado gastando menos tokens, usando o modelo mais barato que resolve bem cada parte. Inteligência cara só onde muda o resultado; volume barato onde o trabalho é mecânico.

Invocar esta skill conta como pedido explícito do usuário para usar subagentes.

## 1. Roteamento: qual modelo para qual tarefa

| Tipo de tarefa | Modelo | Como |
|---|---|---|
| Mecânica e bem delimitada: ler, buscar, extrair, classificar, converter, resumir item a item | **Haiku** | Subagentes `model: "haiku"`, em paralelo |
| Entender o pedido, decompor, integrar, verificar, redigir a resposta, edições que exigem contexto | **Claude da sessão** | Você mesmo, direto |
| Decisão difícil ou cara de errar: plano com caminhos concorrentes, impasse, revisão final de alto impacto | **Opus** | Um subagente `model: "opus"` como advisor, só para opinar |
| Problema que continua sem solução depois do Opus, ou decisão crítica e irreversível em que errar custa muito mais que a consulta | **Fable** | Um subagente `model: "fable"` como advisor de último recurso |

Custo e capacidade crescem nesta ordem: Haiku → Opus → Fable. Suba um degrau só quando o anterior não bastar.

Regra de decisão, nesta ordem:

1. **Cabe em poucos passos seus?** Faça direto. Cada subagente parte do zero e reconstruir contexto custa tokens; delegar tarefa pequena sai mais caro.
2. **Dá para escrever a regra em poucas linhas e o erro é fácil de detectar?** Haiku.
3. **Exige julgamento, contexto da conversa ou é irreversível/voltada para fora** (envios, exclusões, commits, publicações)? Fica com você.
4. **Você está em dúvida real entre caminhos, ou travou duas vezes?** Uma consulta ao Opus. Caminho óbvio não precisa de advisor.
5. **O Opus já opinou e o impasse continua, ou a decisão é crítica e sem volta?** Uma consulta ao Fable, levando junto o que o Opus respondeu. Não comece pelo Fable: é o modelo mais caro e a maioria das dúvidas termina no degrau 4.

**Se a própria sessão já roda em Fable**, você é o degrau mais alto e também o mais caro: não há a quem escalar, então o ganho vem de delegar mais. Passe ao Haiku todo o trabalho mecânico e use o Opus como segunda opinião independente (ele não é mais capaz que você, mas enxerga o problema sem os seus vieses) ou para subtarefas de raciocínio que o Haiku não dá conta.

## 2. Economia de tokens

Estas regras valem para tudo o que você envia e recebe:

- **Briefing mínimo suficiente.** Passe só o que o subagente precisa: tarefa, escopo, critérios, formato. Não cole a conversa nem arquivos inteiros — passe caminhos e deixe o subagente ler.
- **Retorno compacto e estruturado.** Peça linhas de tabela ou campos fixos, com limite de tamanho. Sem narrativa, sem repetir o enunciado, sem transcrever conteúdo lido. É o retorno que entra no seu contexto, então é onde mais se desperdiça.
- **Leia uma vez.** Não releia o que um subagente já leu, exceto para verificação pontual. Leia trechos, não arquivos inteiros, quando souber onde está a informação.
- **Lotes no tamanho certo.** Agrupe itens por subagente (em geral 5–20) para diluir o custo fixo de cada agente; lotes pequenos demais multiplicam esse custo, grandes demais degradam a qualidade.
- **Paralelize o que é independente**, na mesma resposta. Economiza tempo sem custo extra.
- **Advisor com orçamento.** No máximo três consultas ao Opus por tarefa (antes de executar, ao travar, antes de entregar) e, em geral, no máximo uma ao Fable; resposta limitada a ~150 palavras.
- **Refaça só o que falhou.** Lote ruim: corrija o briefing e reenvie aquele lote, não todos.
- **Resposta final enxuta.** Entregue o resultado; não narre o processo.

## 3. Modelos de briefing

**Executor (Haiku)** — segue instruções ao pé da letra e não preenche lacunas; o briefing precisa ser fechado.

```
Tarefa: <ação única e concreta>
Escopo: <caminhos/itens exatos>
Critérios: <regras de decisão; 1 exemplo se ajudar>
Saída, uma linha por item, sem texto adicional:
  item | resultado | evidência (arquivo:linha ou trecho curto) | ALTA ou INCERTO
Na dúvida, marque INCERTO com o motivo em uma frase. Não saia do escopo. Somente leitura.
```

**Advisor (Opus ou Fable)** — não vê a conversa; o briefing precisa ser autossuficiente, mas curto.

```
Você é um advisor: não execute, apenas aconselhe.
Objetivo: <o que se quer e para quê>
Contexto: <fatos apurados, restrições, o que já foi tentado>
Plano atual: <passos e divisão do trabalho>
Dúvida: <a decisão específica>
Já consultado: <só ao escalar para o Fable: o que o Opus recomendou e por que não resolveu>
Responda em até 150 palavras: recomendação, principais riscos, o que mudar. Discorde se for o caso.
```

O conselho é insumo, não ordem: se você tem evidência concreta em contrário, siga a evidência.

## 4. Verificação

Resultado de subagente é evidência a conferir, não fato. Verifique na proporção do risco, não tudo:

- Todos os itens `INCERTO`; amostra dos `ALTA`.
- Valores, datas, base legal e cálculos: revalide na fonte antes de usar.
- Divergência entre executores: resolva lendo a fonte; só leve ao advisor se continuar ambíguo.

## 5. Entrega

Resultado consolidado e, ao final, uma linha de registro:

```
Modelos: N× Haiku (<o que fizeram>) · Opus consultado X× (<sobre o quê>) · Fable consultado X× (<sobre o quê>, se houve) · Verificado: <o quê> · Pendências: <INCERTO em aberto>
```

Relate com fidelidade: se algo não foi verificado ou um lote falhou, diga.

## Exemplo

Pedido: "Classifique as 120 notas fiscais desta pasta por CFOP e aponte as com alíquota divergente."

- Roteamento: 120 itens independentes com regra clara → Haiku. A regra de divergência tem casos-limite → uma consulta ao Opus antes do disparo.
- Execução: 8 Haiku em paralelo, 15 notas cada, uma linha por nota.
- Verificação: todas as divergentes e `INCERTO`, mais amostra das demais.
- Entrega: tabela consolidada + linha de registro.

## Se o ambiente não permitir

- **Sem escolha de modelo por subagente:** mantenha os papéis com o modelo disponível e avise que a economia por modelo não se aplica; as regras da seção 2 continuam valendo.
- **Sem subagentes:** faça em sequência — plano, autocrítica, execução em lotes, verificação — e avise.
