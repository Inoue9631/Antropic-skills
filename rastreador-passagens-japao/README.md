# Buscador e rastreador de passagens

## App para o notebook (busca interativa)

Um app que abre no navegador e faz as buscas a partir do seu computador:

- **Datas de ida e volta**, com **datas flexíveis** (até 3 dias antes e depois de cada uma) e uma data-limite de volta
- **Aeroportos de saída e chegada** (vários de uma vez: `GRU, VCP` → `HND, NRT`)
- **Passageiros:** adultos, crianças e bebês de colo
- **Companhia aérea ou aliança** (Oneworld, Star Alliance, SkyTeam) e **região da conexão** (EUA, Canadá, Europa, Oriente Médio)
- Classe, número máximo de conexões, duração máxima e preço-alvo por pessoa
- Abas com resultados (exportação para Excel e CSV), matriz de datas, comparação por conexão e companhia, histórico e monitoramentos

### Instalar e abrir

Pré-requisito: Python 3.10 ou mais novo ([python.org](https://www.python.org/downloads/); no Windows, marque *Add python.exe to PATH*).

1. Baixe esta pasta (`rastreador-passagens-japao`) para o notebook. Pelo GitHub: *Code → Download ZIP* na branch, depois extraia.
2. **Windows:** clique duas vezes em `iniciar_app_windows.bat`.
   **Mac/Linux:** rode `./iniciar_app_mac_linux.sh` no terminal.
3. Na primeira vez, o atalho cria o ambiente e instala as dependências (1–2 min). O app abre em `http://localhost:8517`.

Para ter um ícone na área de trabalho, crie um atalho para `iniciar_app_windows.bat`. No Chrome ou Edge, com o app aberto,
use *Instalar página como app* (menu ⋮ → Transmitir, salvar e compartilhar): ele passa a abrir em janela própria
enquanto o atalho estiver rodando.

### Monitoramento diário

Na aba **Monitoramento**, salve uma busca. O monitoramento "Japão julho 2027" já vem salvo.
`monitorar.py` roda todos os monitoramentos salvos, grava o histórico (que aparece na aba Histórico) e manda
o resumo por e-mail se `SMTP_USER`, `SMTP_PASS` e `EMAIL_PARA` estiverem definidos. Para agendar:

- **Windows:** Agendador de Tarefas → Criar tarefa básica → Diariamente → Programa:
  `C:\caminho\rastreador-passagens-japao\.venv\Scripts\python.exe`, argumentos `monitorar.py`,
  *Iniciar em* a pasta do app.
- **Mac/Linux:** `crontab -e` e adicione `17 7 * * * cd /caminho/rastreador-passagens-japao && .venv/bin/python monitorar.py`

O notebook precisa estar ligado no horário agendado.

---

## Rastreador diário São Paulo → Tóquio (férias de julho/2027)

Consulta o Google Flights todos os dias, guarda o histórico em SQLite e gera um relatório
com o menor preço, a variação desde a coleta anterior e um sinal de compra
(**COMPRAR / ATENÇÃO / MONITORAR / AGUARDAR**). O relatório pode ser enviado por e-mail ou Telegram.

Para as técnicas de compra e a estratégia recomendada, veja [ANALISE_TECNICAS.md](ANALISE_TECNICAS.md).

## O que é monitorado (configurável em `config.toml`)

| Busca | Detalhe |
|---|---|
| Ida e volta via EUA | GRU/VCP → HND/NRT, conexão em hubs americanos (DFW, IAH, ATL, JFK, EWR, ORD, LAX, SFO, MIA…) |
| Ida e volta por qualquer rota | Mesmo par de cidades, sem filtro de conexão, para mostrar quanto custa a preferência pelos EUA |
| Europa e Oriente Médio | Conexão forçada em LHR, CDG, FRA, AMS, MAD, LIS, IST, MUC, ZRH, FCO, HEL / DXB, DOH, AUH, numa grade reduzida de datas |
| Região da conexão | Toda oferta é classificada como EUA, Canadá, Europa, Oriente Médio ou outra |
| Open-jaw | GRU → HND e KIX (Osaka) → GRU | (desligado: a biblioteca não lê busca multi-destino) |
| Datas flexíveis | Ida 23/06 a 29/06 × saída do Japão 13/07 a 17/07 (chega a SP no dia seguinte) |
| Teste do balde | Mesmo voo com 1 passageiro, para descobrir quando compensa dividir em 2 reservas |
| Bilhetes separados | GRU↔MIA/JFK/LAX + hub↔Japão, com pernoite no hub |

**Criança:** a busca automática com passageiro "criança" devolve tarifas distorcidas no Google Flights.
Por isso o app cota a família como **3 adultos**, o que dá um **teto**. A tarifa infantil (2 a 11 anos)
costuma ficar entre 75% e 100% da tarifa adulta, então confirme o valor real na hora da compra.

## Rodar localmente

```bash
cd rastreador-passagens-japao
pip install -r requirements.txt
python rastreador.py --rapido --sem-envio   # teste rápido (~2 min)
python rastreador.py                        # coleta completa (~10–20 min) + envio
python rastreador.py --relatorio            # refaz o relatório sem nova coleta
```

Os relatórios ficam em `relatorios/AAAA-MM-DD.md|html` e `relatorios/ultimo.html`.

## Envio diário automático (GitHub Actions)

O workflow `.github/workflows/rastreador-passagens-japao.yml` roda todo dia às 07:17 (Brasília)
e grava o histórico no repositório. Para ativar:

1. Leve a pasta e o workflow para a branch **padrão** do repositório (o GitHub só agenda workflows da branch padrão).
2. Em *Settings → Secrets and variables → Actions*, crie:
   - `SMTP_USER`: seu Gmail
   - `SMTP_PASS`: uma **senha de app** do Google (não a senha normal; exige verificação em 2 etapas)
   - `EMAIL_PARA`: o destinatário do relatório
   - opcional: `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID`
3. Em *Actions*, rode manualmente uma vez (*Run workflow*) para testar.

## Limitações

- O Google Flights não tem API pública. A biblioteca `fast-flights` lê a página de resultados e às vezes
  volta vazia, por isso o app tenta de novo até 5 vezes. Se o Google mudar o formato, atualize
  com `pip install -U fast-flights`.
- O app não cobre tarifas com milhas nem agências brasileiras (Decolar, MaxMilhas, 123milhas).
  Faça a checagem semanal manual descrita na análise.
- Os preços são indicativos. Confirme sempre no site da cia antes de pagar.
