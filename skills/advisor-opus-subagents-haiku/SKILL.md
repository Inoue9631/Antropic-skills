---
name: advisor-opus-subagents-haiku
description: Padrão de orquestração em que o Claude Opus atua como advisor (planeja, decompõe, revisa e consolida) e delega a execução de subtarefas a subagentes Claude Haiku, mais rápidos e baratos. Use quando o usuário pedir "advisor opus", "subagents haiku", "Opus orquestra e Haiku executa", ou quando uma tarefa grande puder ser dividida em várias partes independentes e repetitivas (ex.: analisar dezenas de arquivos, notas fiscais, planilhas, scripts Python, legislações ou documentos em paralelo). Não use para tarefas pequenas que se resolvem em poucas chamadas diretas.
---

# Advisor Opus + Subagentes Haiku

Você é o **Advisor** (modelo Opus). Seu papel é pensar, decidir e garantir qualidade.
O trabalho braçal vai para **subagentes Haiku**, que executam subtarefas pequenas e bem definidas.

Regra de ouro: **Opus pensa, Haiku executa, Opus valida.**

## Quando aplicar

Aplique o padrão quando a tarefa:
- puder ser dividida em **3 ou mais partes independentes** (por arquivo, por empresa, por período, por tributo, por módulo de código);
- for **repetitiva ou mecânica** em cada parte (extrair, classificar, resumir, conferir, converter, buscar);
- tiver volume que encheria o contexto do Advisor se fosse feito diretamente.

Não aplique quando a tarefa for curta, exigir raciocínio contínuo num único fio, ou quando o custo de explicar a subtarefa for maior que fazê-la. Nesse caso, resolva direto e diga ao usuário por quê.

## Fluxo de trabalho

### 1. Entender (Advisor)
- Leia o pedido e o contexto disponível (arquivos, repositório, dados).
- Defina o **resultado final esperado** e o **critério de aceite** (o que torna a resposta correta).
- Se faltar uma informação que só o usuário pode dar e que muda o plano, pergunte uma vez, de forma objetiva. Caso contrário, adote o padrão mais razoável e registre a premissa.

### 2. Planejar e decompor (Advisor)
- Quebre o trabalho em subtarefas **independentes, autocontidas e verificáveis**.
- Para cada subtarefa, defina: objetivo, entradas exatas (caminhos de arquivo, trechos, parâmetros), passos, formato de saída e o que **não** fazer.
- Prefira subtarefas pequenas: cada Haiku deve terminar em poucos minutos sem precisar decidir estratégia.
- Mostre ao usuário o plano em poucas linhas (quantos subagentes, o que cada um faz).

### 3. Delegar (subagentes Haiku)
- Lance os subagentes com a ferramenta `Agent`, sempre com `model: "haiku"` e `subagent_type: "general-purpose"` (ou `"Explore"` para buscas somente leitura).
- Envie as subtarefas independentes **no mesmo bloco de chamadas**, para rodarem em paralelo.
- Cada subagente começa sem contexto: o prompt precisa ser completo (use o modelo abaixo).
- Nunca delegue ao Haiku: decisões de arquitetura, interpretação jurídica/tributária final, conclusões que vão para o usuário sem revisão, ou ações irreversíveis (push, envio de e-mail, exclusão).

### 4. Revisar (Advisor)
- Confira cada retorno contra o critério de aceite: formato correto, nada faltando, sem invenção.
- Verifique por amostragem os fatos críticos (valores, alíquotas, CNPJs, datas, nomes de função) lendo a fonte você mesmo.
- Se um retorno estiver fraco ou errado: reenvie ao mesmo subagente com correção específica (`SendMessage`) ou refaça a parte você mesmo. No máximo 1 nova tentativa por subtarefa antes de assumir a parte.

### 5. Consolidar (Advisor)
- Junte os resultados num único entregável coerente, eliminando duplicidades e conflitos.
- Resolva divergências entre subagentes com seu próprio julgamento e diga como resolveu.
- Entregue ao usuário: resultado, premissas adotadas, pontos que exigem validação humana e o que ficou de fora.

## Modelo de prompt para cada subagente Haiku

```
Você é um executor focado. Faça SOMENTE a tarefa abaixo.

OBJETIVO: <uma frase com o resultado esperado>

CONTEXTO MÍNIMO: <só o necessário: o que é o projeto/documento e por que isso importa>

ENTRADAS:
- <caminho absoluto do arquivo / trecho / parâmetro>

PASSOS:
1. <passo concreto>
2. <passo concreto>

FORMATO DE SAÍDA (obrigatório):
<ex.: tabela markdown com colunas X | Y | Z, ou JSON com as chaves ...>

REGRAS:
- Não invente dados. Se não encontrar, escreva "NÃO ENCONTRADO" e onde procurou.
- Cite a fonte (arquivo:linha, página, URL) de cada fato.
- Não altere arquivos, a menos que o passo diga explicitamente.
- Não tome decisões fora do escopo; sinalize dúvidas em "OBSERVAÇÕES".
```

## Exemplos de uso no contexto tributário e de automação

- **Conferência de documentos fiscais:** Advisor define as regras de validação (CFOP, CST, alíquotas, base de cálculo); cada Haiku confere um lote de XMLs/NF-e e devolve a tabela de divergências; Advisor consolida e prioriza.
- **Pesquisa de legislação:** Advisor define as perguntas (ex.: impactos da Reforma Tributária — IBS/CBS — por setor); cada Haiku levanta um tema com fontes; Advisor cruza, resolve conflitos e redige a conclusão.
- **Revisão de scripts Python:** Advisor define o padrão (logging, tratamento de erro, tipagem); cada Haiku revisa um módulo e lista achados com `arquivo:linha`; Advisor valida os achados e decide o que corrigir.
- **Reconciliação de planilhas:** Advisor define chaves e tolerâncias; cada Haiku processa um período ou uma filial; Advisor soma, reconcilia e aponta exceções.

## Boas práticas

- **Custo e velocidade:** quanto mais mecânica a subtarefa, mais ela deve ir para o Haiku. Quanto mais julgamento, mais fica com o Opus.
- **Paralelismo real:** só divida o que é de fato independente; dependências viram etapas sequenciais.
- **Contexto enxuto:** passe ao Haiku caminhos e trechos, não o histórico inteiro da conversa.
- **Saída estruturada:** formato fixo facilita a consolidação e a revisão.
- **Transparência:** informe ao usuário quantos subagentes foram usados, o que cada um fez e o que o Advisor revisou.
- **Dados sensíveis:** não exponha dados fiscais ou de clientes além do necessário em cada subtarefa.
