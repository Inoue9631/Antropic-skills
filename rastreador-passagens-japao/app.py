"""Buscador de passagens: app local (Streamlit).

Rodar:  streamlit run app.py   (ou os atalhos iniciar_app_windows.bat / iniciar_app_mac_linux.sh)
"""
from __future__ import annotations

import io
import json
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import motor

st.set_page_config(page_title="Buscador de passagens", page_icon="✈️", layout="wide")


def brl(v) -> str:
    if v is None or pd.isna(v):
        return "—"
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def dm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}" if iso else "—"


# --------------------------------------------------------------------------- formulário
st.sidebar.title("✈️ Buscador de passagens")
monit = motor.carregar_monitoramentos()
carregar = st.sidebar.selectbox("Carregar busca salva", ["(nova busca)"] + list(monit))
base = motor.Parametros(origens=["GRU"], destinos=["HND", "NRT"], data_ida="2027-06-26",
                        data_volta="2027-07-16", flex_ida_antes=3, flex_ida_depois=3,
                        flex_volta_antes=3, flex_volta_depois=1, adultos=2, criancas=1,
                        volta_limite="2027-07-17")
alvo_base = 9000
if carregar != "(nova busca)":
    base = motor.Parametros(**monit[carregar]["parametros"])
    alvo_base = monit[carregar].get("alvo_pp", alvo_base)

with st.sidebar.form("busca"):
    st.subheader("Trajeto")
    so_ida = st.radio("Tipo", ["Ida e volta", "Só ida"], index=0 if base.data_volta else 1, horizontal=True) == "Só ida"
    origens = st.text_input("Saída (códigos IATA, separados por vírgula)", ", ".join(base.origens),
                            help="Ex.: GRU (Guarulhos), VCP (Viracopos), GIG (Rio)")
    destinos = st.text_input("Chegada (códigos IATA)", ", ".join(base.destinos),
                             help="Ex.: HND (Haneda), NRT (Narita), KIX (Osaka)")

    st.subheader("Datas")
    c1, c2 = st.columns(2)
    ida = c1.date_input("Ida", date.fromisoformat(base.data_ida), format="DD/MM/YYYY")
    volta = c2.date_input("Volta (saída do destino)", date.fromisoformat(base.data_volta or base.data_ida) + (timedelta(0) if base.data_volta else timedelta(days=14)),
                          format="DD/MM/YYYY", disabled=so_ida)
    st.caption("Datas flexíveis: quantos dias antes e depois testar")
    c1, c2, c3, c4 = st.columns(4)
    fia = c1.number_input("Ida −", 0, 3, base.flex_ida_antes)
    fid = c2.number_input("Ida +", 0, 3, base.flex_ida_depois)
    fva = c3.number_input("Volta −", 0, 3, base.flex_volta_antes, disabled=so_ida)
    fvd = c4.number_input("Volta +", 0, 3, base.flex_volta_depois, disabled=so_ida)
    usar_limite = st.checkbox("Não sair do destino depois de uma data (ex.: volta ao trabalho)", value=bool(base.volta_limite), disabled=so_ida)
    limite = st.date_input("Última data de saída do destino", date.fromisoformat(base.volta_limite) if base.volta_limite else volta,
                           format="DD/MM/YYYY", disabled=so_ida or not usar_limite)

    st.subheader("Passageiros")
    c1, c2, c3 = st.columns(3)
    adultos = c1.number_input("Adultos", 1, 9, base.adultos)
    criancas = c2.number_input("Crianças (2–11)", 0, 8, base.criancas)
    bebes = c3.number_input("Bebês no colo", 0, 4, base.bebes_colo)
    como_adulto = st.checkbox("Cotar crianças como adulto (recomendado)", value=base.crianca_como_adulto,
                              help="A busca automática com tarifa infantil costuma devolver preços distorcidos. "
                                   "Como adulto, o valor é um teto: a tarifa infantil real tende a ser igual ou menor.")

    st.subheader("Voo")
    classe_nome = st.selectbox("Classe", list(motor.CLASSES), index=list(motor.CLASSES.values()).index(base.classe))
    regioes = ["Qualquer"] + list(motor.HUBS_REGIAO)
    regiao = st.selectbox("Conexão por", regioes, index=regioes.index(base.regiao) if base.regiao in regioes else 0)
    nomes_cia = {v: k for k, v in motor.COMPANHIAS.items()}
    cias_sel = st.multiselect("Companhias aéreas / alianças (vazio = todas)", list(motor.COMPANHIAS),
                              default=[nomes_cia[c] for c in base.companhias if c in nomes_cia], placeholder="Todas")
    outras_cias = st.text_input("Outras companhias (códigos IATA)", ", ".join(c for c in base.companhias if c not in nomes_cia))
    c1, c2 = st.columns(2)
    max_paradas = c1.selectbox("Máx. conexões", [0, 1, 2], index=base.max_paradas)
    max_dur = c2.number_input("Duração máx. (h)", 10, 60, base.max_duracao_h)
    alvo_pp = st.number_input("Preço-alvo por pessoa (R$)", 0, 200000, alvo_base, step=500)

    buscar = st.form_submit_button("🔎 Buscar", type="primary", width="stretch")

params = motor.Parametros(
    origens=motor.codigos(origens), destinos=motor.codigos(destinos), data_ida=ida.isoformat(),
    data_volta=None if so_ida else volta.isoformat(),
    flex_ida_antes=int(fia), flex_ida_depois=int(fid),
    flex_volta_antes=0 if so_ida else int(fva), flex_volta_depois=0 if so_ida else int(fvd),
    adultos=int(adultos), criancas=int(criancas), bebes_colo=int(bebes), crianca_como_adulto=como_adulto,
    classe=motor.CLASSES[classe_nome], max_paradas=int(max_paradas),
    regiao=None if regiao == "Qualquer" else regiao,
    companhias=[motor.COMPANHIAS[c] for c in cias_sel] + motor.codigos(outras_cias),
    max_duracao_h=int(max_dur), volta_limite=limite.isoformat() if (usar_limite and not so_ida) else None,
)
n_combos = len(params.combinacoes())
st.sidebar.caption(f"{n_combos} combinações · cerca de {max(1, round(n_combos * 9 / 60))} min de busca")

# --------------------------------------------------------------------------- execução
st.title("Buscador de passagens")
st.caption("Preços do Google Flights, consultados a partir deste computador. Confirme sempre no site da companhia antes de pagar.")

if buscar:
    if not params.origens or not params.destinos:
        st.error("Informe ao menos um aeroporto de saída e um de chegada.")
    elif n_combos == 0:
        st.error("Nenhuma combinação de datas válida (a volta precisa ser depois da ida).")
    else:
        barra = st.progress(0.0, text="Iniciando…")

        def progresso(n, total, rotulo):
            barra.progress(n / total, text=f"Buscando {n}/{total}: {rotulo}")

        ofertas, falhas = motor.buscar(params, progresso)
        barra.empty()
        st.session_state["resultado"] = {"ofertas": ofertas, "falhas": falhas, "params": params, "alvo_pp": alvo_pp}
        motor.gravar(carregar if carregar != "(nova busca)" else "avulsa: " + params.descricao(), params, ofertas)

res = st.session_state.get("resultado")
if not res:
    st.info("Preencha a busca na barra lateral e clique em **Buscar**. Com datas flexíveis, o app testa todas as combinações de ida e volta.")
    st.stop()

ofertas, falhas, p, alvo = res["ofertas"], res["falhas"], res["params"], res["alvo_pp"]
if falhas:
    st.warning(f"{len(falhas)} combinação(ões) não responderam (o Google às vezes recusa uma consulta): {', '.join(falhas[:6])}"
               + ("…" if len(falhas) > 6 else ""))
if not ofertas:
    st.error("Nenhuma oferta encontrada com esses filtros.")
    st.stop()

df = pd.DataFrame(ofertas)
pax = p.pax_total
melhor = df.iloc[0]
alvo_total = alvo * pax

# --------------------------------------------------------------------------- destaques
c1, c2, c3, c4 = st.columns(4)
c1.metric("Menor total", brl(melhor.preco_total),
          delta=(f"{brl(abs(melhor.preco_total - alvo_total))} {'abaixo' if melhor.preco_total <= alvo_total else 'acima'} do alvo") if alvo else None,
          delta_color="normal" if melhor.preco_total <= alvo_total else "inverse")
c2.metric("Por pessoa", brl(melhor.preco_pp))
c3.metric("Datas", f"{dm(melhor.ida)} → {dm(melhor.volta)}" if melhor.volta else dm(melhor.ida))
c4.metric("Companhia", f"{melhor.cias}")
c4.caption(f"Conexão: {melhor.conexao}")
if alvo and melhor.preco_total <= alvo_total:
    st.success("**COMPRAR:** há opção no preço-alvo ou abaixo. Confira no site da companhia; pela ANAC, dá para desistir sem custo em até 24h se a compra for 7 dias ou mais antes do voo.")
st.caption(f"{p.descricao()} · {p.adultos} adulto(s), {p.criancas} criança(s), {p.bebes_colo} bebê(s)"
           + (" · crianças cotadas como adulto" if p.crianca_como_adulto and p.criancas else ""))

aba_res, aba_matriz, aba_comp, aba_hist, aba_mon, aba_dicas = st.tabs(
    ["Resultados", "Matriz de datas", "Por conexão e companhia", "Histórico", "Monitoramento", "Dicas"])

with aba_res:
    c1, c2 = st.columns(2)
    f_con = c1.multiselect("Filtrar conexão", sorted(df.conexao.unique()), placeholder="Todas")
    f_cia = c2.multiselect("Filtrar companhia", sorted({c for x in df.cias for c in x.split(", ")}), placeholder="Todas")
    vis = df
    if f_con:
        vis = vis[vis.conexao.isin(f_con)]
    if f_cia:
        vis = vis[vis.cias.apply(lambda x: any(c in x for c in f_cia))]
    vis = vis.drop_duplicates(["ida", "volta", "rota_ida", "preco_total"])
    tabela = vis.assign(duracao=vis.duracao_ida_min.map(lambda m: f"{m // 60}h{m % 60:02d}"))[
        ["ida", "volta", "origem", "destino", "preco_total", "preco_pp", "cias", "conexao", "rota_ida",
         "saida_ida", "chegada_ida", "duracao", "link"]]
    st.dataframe(tabela, hide_index=True, width="stretch", column_config={
        "ida": "Ida", "volta": "Volta", "origem": "De", "destino": "Para",
        "preco_total": st.column_config.NumberColumn("Total (R$)", format="localized"),
        "preco_pp": st.column_config.NumberColumn("Por pessoa (R$)", format="localized"),
        "cias": "Companhias", "conexao": "Conexão", "rota_ida": "Rota de ida",
        "saida_ida": "Saída", "chegada_ida": "Chegada", "duracao": "Duração",
        "link": st.column_config.LinkColumn("Google Flights", display_text="abrir"),
    })
    xlsx = io.BytesIO()
    with pd.ExcelWriter(xlsx, engine="openpyxl") as w:
        tabela.to_excel(w, index=False, sheet_name="Ofertas")
    c1, c2 = st.columns(2)
    c1.download_button("⬇️ Excel", xlsx.getvalue(), "passagens.xlsx", width="stretch")
    c2.download_button("⬇️ CSV", tabela.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                       "passagens.csv", width="stretch")

with aba_matriz:
    if p.data_volta:
        destino_m = st.radio("Destino", ["Todos"] + sorted(df.destino.unique()), horizontal=True)
        base_m = df if destino_m == "Todos" else df[df.destino == destino_m]
        piv = base_m.pivot_table(index="ida", columns="volta", values="preco_total", aggfunc="min")
        piv.index = [dm(i) for i in piv.index]
        piv.columns = [dm(c) for c in piv.columns]
        st.caption("Linhas: ida · colunas: saída do destino · menor total. Verde = mais barato.")
        st.dataframe(piv.style.format(brl).background_gradient(cmap="RdYlGn_r", axis=None), width="stretch")
    else:
        st.bar_chart(df.groupby("ida").preco_total.min().rename(index=dm))

with aba_comp:
    c1, c2 = st.columns(2)
    por_con = df.groupby("conexao").preco_total.min().sort_values()
    c1.subheader("Menor total por região de conexão")
    c1.bar_chart(por_con)
    c1.dataframe(por_con.map(brl).rename("Menor total"), width="stretch")
    cias = df.assign(cia=df.cias.str.split(", ")).explode("cia").groupby("cia").preco_total.min().sort_values().head(12)
    c2.subheader("Menor total por companhia")
    c2.bar_chart(cias)
    c2.dataframe(cias.map(brl).rename("Menor total"), width="stretch")

with aba_hist:
    nomes = ["avulsa: " + p.descricao()] + list(motor.carregar_monitoramentos())
    escolha = st.selectbox("Busca", nomes)
    h = pd.DataFrame(motor.historico(escolha))
    if h.empty:
        st.info("Ainda não há histórico para esta busca. Cada busca (no app ou no monitoramento diário) entra aqui.")
    else:
        st.line_chart(h.set_index("dia")[["menor_total"]])
        st.dataframe(h.assign(menor_total=h.menor_total.map(brl), menor_pp=h.menor_pp.map(brl)),
                     hide_index=True, width="stretch")

with aba_mon:
    st.write("Salve esta busca para o **monitoramento diário** (`monitorar.py`), que roda sozinho no agendador do "
             "computador, grava o histórico e pode mandar o resumo por e-mail.")
    nome = st.text_input("Nome do monitoramento", carregar if carregar != "(nova busca)" else "Japão julho 2027")
    if st.button("💾 Salvar monitoramento"):
        motor.salvar_monitoramento(nome, p, int(alvo))
        st.success(f"Monitoramento “{nome}” salvo. Ele aparece em “Carregar busca salva”.")
    mons = motor.carregar_monitoramentos()
    if mons:
        st.write("Monitoramentos salvos:")
        for k, v in mons.items():
            c1, c2 = st.columns([5, 1])
            c1.write(f"**{k}** · {motor.Parametros(**v['parametros']).descricao()} · alvo {brl(v['alvo_pp'])}/pessoa")
            if c2.button("Remover", key="rm-" + k):
                motor.remover_monitoramento(k)
                st.rerun()

with aba_dicas:
    st.markdown("""
- **Datas flexíveis** e **vários aeroportos** (HND × NRT, GRU × VCP) são a forma mais simples de economizar.
- **Teste do balde:** se 1 passageiro sai bem mais barato que a média da família, a classe tarifária barata tem
  menos lugares que o grupo. Divida em 2 reservas no mesmo voo.
- **Milhas:** transfira pontos (Livelo, Esfera) só com bônus de 80–100%. Combine ida em milhas e volta em dinheiro.
- **Compre em reais** no site brasileiro da companhia: sem IOF de 3,5% e com parcelamento.
- **24h para desistir** (ANAC Res. 400, art. 11; DOT nos voos que tocam os EUA): compre no alvo e continue olhando.
- **Documentos:** conexão nos EUA exige visto americano; no Canadá, eTA. Confirme as regras de trânsito de cada país.
- **Crianças:** confirme a tarifa infantil no site da companhia; o app cota como adulto por padrão.
""")
