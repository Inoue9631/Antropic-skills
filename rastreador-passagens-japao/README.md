# Rastreador diário de passagens São Paulo → Tóquio (férias de julho/2027)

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
