#!/usr/bin/env python3
"""Rastreador diário de passagens São Paulo -> Japão (férias de julho/2027).

Consulta o Google Flights (via biblioteca fast-flights, sem chave de API),
grava o histórico em SQLite, compara com os dias anteriores e gera um
relatório diário (Markdown + HTML). Envia por e-mail se as variáveis SMTP
estiverem configuradas.

Uso:
    python rastreador.py              # coleta + relatório + e-mail (se configurado)
    python rastreador.py --rapido     # só GRU, ida preferida, volta preferida (teste)
    python rastreador.py --relatorio  # só refaz o relatório com o que já está no banco
"""
from __future__ import annotations

import argparse
import json
import os
import smtplib
import sqlite3
import statistics
import sys
import time
import tomllib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from fast_flights import FlightQuery, Passengers, create_query, get_flights

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "dados" / "historico.sqlite"
REL_DIR = BASE / "relatorios"
BRT = timezone(timedelta(hours=-3))

# Aeroportos dos EUA usados para classificar a conexão (além dos hubs do config)
AEROPORTOS_EUA = {
    "ATL", "BOS", "CLT", "DEN", "DFW", "DTW", "EWR", "FLL", "HNL", "IAD", "IAH",
    "JFK", "LAS", "LAX", "MCO", "MIA", "MSP", "ORD", "PHL", "PHX", "SEA", "SFO",
    "SLC", "TPA", "SAN", "PDX", "AUS", "BWI",
}
AEROPORTOS_CANADA = {"YYZ", "YUL", "YVR", "YYC", "YEG", "YOW"}
AEROPORTOS_EUROPA = {
    "LHR", "LGW", "CDG", "ORY", "FRA", "MUC", "AMS", "MAD", "BCN", "LIS", "OPO", "FCO", "MXP",
    "ZRH", "GVA", "VIE", "BRU", "CPH", "ARN", "OSL", "HEL", "IST", "SAW", "DUB", "WAW", "PRG",
}
AEROPORTOS_ORIENTE_MEDIO = {"DXB", "DOH", "AUH", "JED", "RUH", "AMM", "BAH", "MCT", "KWI"}


def regiao_conexao(pontos: list[str]) -> str:
    """Região da primeira conexão fora do Brasil (EUA, Canadá, Europa, Oriente Médio ou Outra)."""
    for p in pontos:
        if p in AEROPORTOS_EUA:
            return "EUA"
        if p in AEROPORTOS_CANADA:
            return "Canadá"
        if p in AEROPORTOS_EUROPA:
            return "Europa"
        if p in AEROPORTOS_ORIENTE_MEDIO:
            return "Oriente Médio"
    return "Outra" if pontos else "Direto"


# --------------------------------------------------------------------------- busca
@dataclass
class Busca:
    chave: str
    tipo: str  # via_eua | qualquer | open_jaw
    origem: str
    destino: str
    volta_de: str
    data_ida: str
    data_volta: str
    conexoes: list[str] | None = None
    preferida: bool = False
    adultos: int | None = None   # sobrescreve passageiros (teste do balde)
    criancas: int | None = None
    hub: str = ""


@dataclass
class Oferta:
    busca: Busca
    preco_total: int
    cias: list[str]
    trechos: list[dict]
    url: str
    paradas: int = 0
    duracao_min: int = 0
    via_eua: bool = False
    pontos_conexao: list[str] = field(default_factory=list)

    @property
    def rota(self) -> str:
        if not self.trechos:
            return ""
        cods = [self.trechos[0]["de"]] + [t["para"] for t in self.trechos]
        return " > ".join(cods)


def montar_buscas(cfg: dict, rapido: bool = False) -> list[Busca]:
    v = cfg["viagem"]
    origens = v["origens"][:1] if rapido else v["origens"]
    destinos = v["destinos"]
    idas = [v["data_ida_preferida"]] if rapido else v["datas_ida"]
    voltas = [v["data_volta_preferida"]] if rapido else v["datas_volta"]
    buscas: list[Busca] = []
    for ida in idas:
        for volta in voltas:
            pref = ida == v["data_ida_preferida"] and volta == v["data_volta_preferida"]
            for o in origens:
                for d in destinos:
                    if v.get("buscar_filtro_eua", True):
                        buscas.append(Busca(f"eua|{o}-{d}|{ida}|{volta}", "via_eua", o, d, d,
                                            ida, volta, v["hubs_eua"], pref))
                    if v.get("comparar_outras_rotas", True):
                        buscas.append(Busca(f"livre|{o}-{d}|{ida}|{volta}", "qualquer", o, d, d,
                                            ida, volta, None, pref))
            if v.get("open_jaw") and not rapido:
                for kix in v.get("open_jaw_volta_de", []):
                    buscas.append(Busca(f"openjaw|GRU-HND/{kix}-GRU|{ida}|{volta}", "open_jaw",
                                        "GRU", "HND", kix, ida, volta, None, pref))
    # Conexão forçada por região (Europa, Oriente Médio...), numa grade de datas reduzida
    for nome, reg in ({} if rapido else cfg.get("regioes", {})).items():
        for ida in reg.get("datas_ida", []):
            for volta in reg.get("datas_volta", []):
                pref = ida == v["data_ida_preferida"] and volta == v["data_volta_preferida"]
                for d in destinos:
                    buscas.append(Busca(f"{nome}|GRU-{d}|{ida}|{volta}", nome, "GRU", d, d,
                                        ida, volta, reg["hubs"], pref))
    # Teste do "balde": mesmo voo com 1 adulto, nas datas preferidas
    if cfg.get("tecnicas", {}).get("teste_balde", True):
        ida, volta = v["data_ida_preferida"], v["data_volta_preferida"]
        for d in destinos:
            buscas.append(Busca(f"balde|GRU-{d}|{ida}|{volta}", "balde", "GRU", d, d, ida, volta,
                                None, True, adultos=1, criancas=0))
    # Bilhetes separados com posicionamento num hub dos EUA
    sep = cfg.get("bilhetes_separados", {})
    if sep.get("ativo") and not rapido:
        for hub in sep.get("hubs", []):
            buscas.append(Busca(f"sepbr|GRU-{hub}|{sep['br_ida']}|{sep['br_volta']}", "sep_br", "GRU", hub, hub,
                                sep["br_ida"], sep["br_volta"], None, False, hub=hub))
            for d in destinos:
                buscas.append(Busca(f"sepjp|{hub}-{d}|{sep['jp_ida']}|{sep['jp_volta']}", "sep_jp", hub, d, d,
                                    sep["jp_ida"], sep["jp_volta"], None, False, hub=hub))
    return buscas


def _passageiros(b: Busca, v: dict) -> Passengers:
    if b.adultos is not None:
        return Passengers(adults=b.adultos, children=b.criancas or 0)
    if v.get("crianca_como_adulto", True):
        # A busca automática com passageiro CHD devolve um subconjunto distorcido de tarifas
        # (testado em 12/12/2026). Tarifa de criança <= tarifa de adulto, então cotar como
        # adulto dá um TETO conservador; o preço real com a criança tende a ser igual ou menor.
        return Passengers(adults=v["adultos"] + v["criancas"])
    return Passengers(adults=v["adultos"], children=v["criancas"])


def _query(b: Busca, cfg: dict):
    v = cfg["viagem"]
    max_dur = int(v.get("max_duracao_horas", 42) * 60)
    ida = FlightQuery(date=b.data_ida, from_airport=b.origem, to_airport=b.destino,
                      connecting_airports=b.conexoes, max_duration_minutes=max_dur)
    volta = FlightQuery(date=b.data_volta, from_airport=b.volta_de, to_airport=b.origem,
                        connecting_airports=b.conexoes, max_duration_minutes=max_dur)
    return create_query(
        flights=[ida, volta],
        trip="multi-city" if b.tipo == "open_jaw" else "round-trip",
        seat=v.get("classe", "economy"),
        passengers=_passageiros(b, v),
        currency=v.get("moeda", "BRL"),
        language=v.get("idioma", "pt-BR"),
        max_stops=v.get("max_paradas", 2),
    )


def executar_busca(b: Busca, cfg: dict) -> list[Oferta]:
    ex = cfg.get("execucao", {})
    q = _query(b, cfg)
    ultimo_erro = None
    for tentativa in range(ex.get("tentativas", 5)):
        try:
            res = get_flights(q)
            break
        except Exception as e:  # página sem resultados / bloqueio momentâneo
            ultimo_erro = e
            time.sleep(ex.get("pausa_segundos", 4) + 2 * tentativa)
    else:
        print(f"  ! falhou: {b.chave} ({ultimo_erro})", file=sys.stderr)
        return []

    ofertas = []
    for f in res:
        trechos = [{
            "de": s.from_airport.code, "para": s.to_airport.code,
            "saida": "%04d-%02d-%02d %02d:%02d" % (*s.departure.date, *s.departure.time),
            "chegada": "%04d-%02d-%02d %02d:%02d" % (*s.arrival.date, *s.arrival.time),
            "duracao": s.duration, "aviao": s.plane_type,
        } for s in f.flights]
        pontos = [t["para"] for t in trechos[:-1]]
        ofertas.append(Oferta(
            busca=b, preco_total=int(f.price), cias=list(f.airlines), trechos=trechos,
            url=q.url(), paradas=len(pontos), duracao_min=sum(t["duracao"] for t in trechos),
            via_eua=any(p in AEROPORTOS_EUA or (b.tipo == "via_eua" and p in (b.conexoes or [])) for p in pontos),
            pontos_conexao=pontos,
        ))
    # Descarta resultados sem preço (Google às vezes devolve 0)
    return [o for o in ofertas if o.preco_total > 0]


# --------------------------------------------------------------------------- banco
SCHEMA = """
CREATE TABLE IF NOT EXISTS cotacoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    coletado_em TEXT NOT NULL,
    dia TEXT NOT NULL,
    chave TEXT NOT NULL,
    tipo TEXT NOT NULL,
    origem TEXT, destino TEXT, volta_de TEXT,
    data_ida TEXT, data_volta TEXT,
    preco_total INTEGER NOT NULL,
    preco_pp REAL NOT NULL,
    cias TEXT, rota TEXT, paradas INTEGER, duracao_min INTEGER,
    via_eua INTEGER, trechos TEXT, url TEXT
);
CREATE INDEX IF NOT EXISTS ix_dia ON cotacoes(dia);
CREATE INDEX IF NOT EXISTS ix_chave ON cotacoes(chave, dia);
"""


def conectar() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    colunas = {r["name"] for r in con.execute("PRAGMA table_info(cotacoes)")}
    if "regiao" not in colunas:
        con.execute("ALTER TABLE cotacoes ADD COLUMN regiao TEXT")
        for r in con.execute("SELECT id, rota FROM cotacoes").fetchall():
            pontos = (r["rota"] or "").split(" > ")[1:-1]
            con.execute("UPDATE cotacoes SET regiao=? WHERE id=?", (regiao_conexao(pontos), r["id"]))
        con.commit()
    return con


def gravar(con: sqlite3.Connection, ofertas: list[Oferta], pax: int, agora: datetime) -> None:
    dia = agora.date().isoformat()
    con.executemany(
        """INSERT INTO cotacoes (coletado_em, dia, chave, tipo, origem, destino, volta_de,
           data_ida, data_volta, preco_total, preco_pp, cias, rota, paradas, duracao_min,
           via_eua, trechos, url, regiao) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [(agora.isoformat(timespec="seconds"), dia, o.busca.chave, o.busca.tipo, o.busca.origem,
          o.busca.destino, o.busca.volta_de, o.busca.data_ida, o.busca.data_volta,
          o.preco_total, round(o.preco_total / (o.busca.adultos + o.busca.criancas
                               if o.busca.adultos is not None else pax), 2), ", ".join(o.cias), o.rota, o.paradas,
          o.duracao_min, int(o.via_eua), json.dumps(o.trechos, ensure_ascii=False), o.url,
          regiao_conexao(o.pontos_conexao))
         for o in ofertas],
    )
    con.commit()


# --------------------------------------------------------------------------- análise
def brl(v: float) -> str:
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def hm(minutos: int) -> str:
    return f"{minutos // 60}h{minutos % 60:02d}"


def ddmm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}"


def melhor_por_dia(con, filtro_sql: str = "1=1", params: tuple = ()) -> list[sqlite3.Row]:
    return con.execute(
        f"SELECT dia, MIN(preco_total) AS minimo FROM cotacoes WHERE {filtro_sql} "
        "GROUP BY dia ORDER BY dia", params).fetchall()


def melhor_oferta(con, dia: str, filtro_sql: str = "1=1", params: tuple = ()):
    return con.execute(
        f"SELECT * FROM cotacoes WHERE dia=? AND {filtro_sql} ORDER BY preco_total, duracao_min LIMIT 1",
        (dia, *params)).fetchone()


def sinal(atual: float, serie: list[float], alvo_total: float, queda_pct: float) -> tuple[str, str]:
    """Retorna (sinal, justificativa)."""
    if atual <= alvo_total:
        return "COMPRAR", f"abaixo do preço-alvo ({brl(alvo_total)} no total)"
    if len(serie) >= 2:
        anterior = serie[-2]
        minimo_hist = min(serie[:-1])
        if atual < minimo_hist:
            return "ATENÇÃO", f"menor preço desde o início do monitoramento (antes: {brl(minimo_hist)})"
        if anterior and (anterior - atual) / anterior * 100 >= queda_pct:
            return "ATENÇÃO", f"queda de {(anterior - atual) / anterior * 100:.1f}% em relação à coleta anterior"
        if len(serie) >= 7:
            mediana = statistics.median(serie[-30:])
            if atual > mediana * 1.08:
                return "AGUARDAR", f"acima da mediana recente ({brl(mediana)})"
    return "MONITORAR", "sem gatilho de compra hoje"


PRINCIPAIS = "tipo IN ('via_eua','qualquer','open_jaw','europa','oriente_medio')"


def secao_tecnicas(con, cfg: dict, dia: str, pax: int) -> list[str]:
    md = []
    v = cfg["viagem"]
    # Teste do balde
    for d in v["destinos"]:
        um = con.execute("SELECT MIN(preco_total) m FROM cotacoes WHERE dia=? AND tipo='balde' AND destino=?",
                         (dia, d)).fetchone()["m"]
        fam = con.execute(f"SELECT MIN(preco_pp) m FROM cotacoes WHERE dia=? AND {PRINCIPAIS} AND origem='GRU' "
                          "AND destino=? AND tipo='qualquer' AND data_ida=? AND data_volta=?",
                          (dia, d, v["data_ida_preferida"], v["data_volta_preferida"])).fetchone()["m"]
        if um and fam:
            if not md:
                md += ["## Teste do balde (1 passageiro vs. família, datas preferidas, GRU)",
                       "| Destino | 1 adulto | Média por pessoa (2+1) | Leitura |", "|---|---|---|---|"]
            dif = (fam - um) / fam * 100
            leitura = ("**separe em 2 reservas** (balde barato com menos de 3 lugares)" if dif >= 8
                       else "sem ganho em separar")
            md.append(f"| {d} | {brl(um)} | {brl(fam)} | {leitura} ({dif:+.0f}%) |")
    # Bilhetes separados
    sep = cfg.get("bilhetes_separados", {})
    if sep.get("ativo"):
        linhas = []
        for hub in sep.get("hubs", []):
            br = con.execute("SELECT MIN(preco_total) m FROM cotacoes WHERE dia=? AND tipo='sep_br' AND destino=?",
                             (dia, hub)).fetchone()["m"]
            jp = con.execute("SELECT MIN(preco_total) m, destino FROM cotacoes WHERE dia=? AND tipo='sep_jp' AND origem=?",
                             (dia, hub)).fetchone()
            if br and jp["m"]:
                linhas.append((br + jp["m"], hub, br, jp["m"], jp["destino"]))
        if linhas:
            ref = con.execute(f"SELECT MIN(preco_total) m FROM cotacoes WHERE dia=? AND {PRINCIPAIS}", (dia,)).fetchone()["m"]
            md += ["", "## Bilhetes separados com posicionamento num hub dos EUA (risco de conexão por sua conta)",
                   f"Datas: GRU↔hub {ddmm(sep['br_ida'])}–{ddmm(sep['br_volta'])} · hub↔Japão {ddmm(sep['jp_ida'])}–{ddmm(sep['jp_volta'])}",
                   "", "| Hub | GRU↔hub | hub↔Japão | Soma | vs. bilhete único |", "|---|---|---|---|---|"]
            for soma, hub, br, jp, dest in sorted(linhas):
                eco = f"{brl(ref - soma)} mais barato" if ref and soma < ref else (f"{brl(soma - ref)} mais caro" if ref else "-")
                md.append(f"| {hub} | {brl(br)} | {brl(jp)} ({dest}) | **{brl(soma)}** | {eco} |")
            md.append("\nSó vale a pena com economia acima de ~R$ 4–5 mil, pernoite ou conexão de 6h ou mais, e visto americano para os 3.")
    return md


def montar_relatorio(con, cfg: dict, dia: str) -> tuple[str, str, str]:
    v, al = cfg["viagem"], cfg["alertas"]
    pax = v["adultos"] + v["criancas"]
    alvo_total = al["alvo_por_pessoa"] * pax

    P = PRINCIPAIS
    blocos = [
        ("Melhor geral (qualquer rota)", P, ()),
        ("Melhor via EUA", f"{P} AND via_eua=1", ()),
        ("Melhor sem folga extra (ida a partir do início das férias)",
         f"{P} AND data_ida>=?", (v.get("ferias_inicio", v["data_ida_preferida"]),)),
        ("Melhor nas datas preferidas (ida 26/06, volta 16/07, chegada 17/07)",
         f"{P} AND data_ida=? AND data_volta=?", (v["data_ida_preferida"], v["data_volta_preferida"])),
        ("Melhor via EUA nas datas preferidas", f"{P} AND via_eua=1 AND data_ida=? AND data_volta=?",
         (v["data_ida_preferida"], v["data_volta_preferida"])),
    ]

    titulo = f"Passagens SP → Tóquio | {ddmm(dia)}"
    md = [f"# {titulo}",
          f"2 adultos + 1 criança · ida e volta · econômica · valores totais em BRL (Google Flights)\n"]
    resumo_assunto = ""
    linhas_tab = []
    for nome, filtro, params in blocos:
        of = melhor_oferta(con, dia, filtro, params)
        if not of:
            md.append(f"## {nome}\n_Sem resultado hoje._\n")
            continue
        serie = [r["minimo"] for r in melhor_por_dia(con, filtro, params)]
        s, why = sinal(of["preco_total"], serie, alvo_total, al["queda_relevante_pct"])
        var = ""
        if len(serie) >= 2 and serie[-2]:
            delta = of["preco_total"] - serie[-2]
            var = f"{'+' if delta > 0 else ''}{brl(delta)} vs. coleta anterior"
        minimo = min(serie)
        trechos = json.loads(of["trechos"])
        md += [
            f"## {nome}",
            f"**{brl(of['preco_total'])}** no total · {brl(of['preco_pp'])} por pessoa · **{s}** ({why})",
            "",
            f"- Datas: ida {ddmm(of['data_ida'])} · volta {ddmm(of['data_volta'])} (saída do Japão)",
            f"- Cias: {of['cias']} · {of['paradas']} conexão(ões) · ida em {hm(of['duracao_min'])}",
            f"- Rota de ida: {of['rota']}",
            f"- Menor preço já visto nesta categoria: {brl(minimo)}" + (f" · {var}" if var else ""),
            f"- [Abrir no Google Flights]({of['url']})",
            "",
            "| Trecho | Saída | Chegada | Duração |",
            "|---|---|---|---|",
            *[f"| {t['de']} → {t['para']} | {t['saida']} | {t['chegada']} | {hm(t['duracao'])} |" for t in trechos],
            "",
        ]
        linhas_tab.append((nome, of, s))
        if not resumo_assunto:
            resumo_assunto = f"{brl(of['preco_total'])} ({s})"

    # Melhor por região de conexão
    md.append("## Melhor por região de conexão (hoje)")
    md.append("| Região | Total (3) | Por pessoa | Cias | Ida | Sai do Japão | Rota de ida | Duração da ida |")
    md.append("|---|---|---|---|---|---|---|---|")
    regs = con.execute(f"""SELECT regiao, MIN(preco_total) m FROM cotacoes WHERE dia=? AND {PRINCIPAIS}
                          AND regiao IS NOT NULL GROUP BY regiao ORDER BY m""", (dia,)).fetchall()
    for rg in regs:
        r = con.execute(f"SELECT * FROM cotacoes WHERE dia=? AND {PRINCIPAIS} AND regiao=? "
                        "ORDER BY preco_total, duracao_min LIMIT 1", (dia, rg["regiao"])).fetchone()
        md.append(f"| {rg['regiao']} | {brl(r['preco_total'])} | {brl(r['preco_total'] / pax)} | {r['cias']} | "
                  f"{ddmm(r['data_ida'])} | {ddmm(r['data_volta'])} | {r['rota']} | {hm(r['duracao_min'])} |")
    md.append("Europa e Oriente Médio são buscados numa grade de datas reduzida (ver config.toml).\n")

    # Matrizes de datas flexíveis (ida x saída do Japão)
    inicio = v.get("ferias_inicio", v["data_ida_preferida"])
    idas = [r[0] for r in con.execute(f"SELECT DISTINCT data_ida FROM cotacoes WHERE dia=? AND {PRINCIPAIS} ORDER BY 1", (dia,))]
    voltas = [r[0] for r in con.execute(f"SELECT DISTINCT data_volta FROM cotacoes WHERE dia=? AND {PRINCIPAIS} ORDER BY 1", (dia,))]
    for titulo_m, filtro in (("via EUA", "via_eua=1"), ("qualquer rota", "1=1")):
        celulas = {(r["data_ida"], r["data_volta"]): r["m"] for r in con.execute(
            f"SELECT data_ida, data_volta, MIN(preco_total) m FROM cotacoes WHERE dia=? AND {PRINCIPAIS} AND {filtro} "
            "GROUP BY data_ida, data_volta", (dia,))}
        if not celulas:
            continue
        minimo = min(celulas.values())
        md.append(f"## Datas flexíveis: menor total da família, {titulo_m} (hoje)")
        md.append("Linhas: dia da ida. Colunas: saída do Japão (chega a SP no dia seguinte). ★ = menor da matriz; "
                  "* = ida antes do início das férias (exige folga).")
        md.append("| Ida \\ Volta | " + " | ".join(f"{ddmm(x)} (chega {ddmm((date.fromisoformat(x) + timedelta(days=1)).isoformat())})" for x in voltas) + " |")
        md.append("|---|" + "---|" * len(voltas))
        for i in idas:
            cels = []
            for x in voltas:
                m = celulas.get((i, x))
                cels.append("-" if m is None else (f"**{brl(m)}** ★" if m == minimo else brl(m)))
            md.append(f"| {ddmm(i)}{'*' if i < inicio else ''} | " + " | ".join(cels) + " |")
        md.append("")

    md += [""] + secao_tecnicas(con, cfg, dia, pax)

    # Evolução
    serie = melhor_por_dia(con, PRINCIPAIS)
    if len(serie) > 1:
        md.append("\n## Evolução do menor preço (geral)")
        md.append("| Dia | Menor total | Por pessoa |")
        md.append("|---|---|---|")
        for r in serie[-15:]:
            md.append(f"| {ddmm(r['dia'])} | {brl(r['minimo'])} | {brl(r['minimo'] / pax)} |")

    md.append(f"\nPreço-alvo configurado: {brl(al['alvo_por_pessoa'])} por pessoa ({brl(alvo_total)} no total). "
              "Os preços do Google Flights são indicativos: confirme na cia aérea antes de comprar.")
    texto = "\n".join(md)
    assunto = f"[Japão 2027] {titulo}: {resumo_assunto}"
    return assunto, texto, md_para_html(texto)


def md_para_html(md: str) -> str:
    """Conversor mínimo de Markdown -> HTML (sem dependências)."""
    import html
    import re
    out, em_tabela = [], False
    for linha in md.splitlines():
        if linha.startswith("|"):
            cels = [c.strip() for c in linha.strip("|").split("|")]
            if all(set(c) <= {"-"} for c in cels):
                continue
            tag = "th" if not em_tabela else "td"
            if not em_tabela:
                out.append("<table>")
                em_tabela = True
            out.append("<tr>" + "".join(f"<{tag}>{_inline(html.escape(c))}</{tag}>" for c in cels) + "</tr>")
            continue
        if em_tabela:
            out.append("</table>")
            em_tabela = False
        if linha.startswith("# "):
            out.append(f"<h1>{html.escape(linha[2:])}</h1>")
        elif linha.startswith("## "):
            out.append(f"<h2>{html.escape(linha[3:])}</h2>")
        elif linha.startswith("- "):
            out.append(f"<li>{_inline(html.escape(linha[2:]))}</li>")
        elif linha.strip():
            out.append(f"<p>{_inline(html.escape(linha))}</p>")
    if em_tabela:
        out.append("</table>")
    corpo = "\n".join(out)
    corpo = re.sub(r"((?:<li>.*?</li>\n?)+)", r"<ul>\1</ul>", corpo)
    estilo = ("body{font-family:Arial,sans-serif;max-width:860px;margin:auto;color:#1f2933}"
              "h1{color:#b3261e}h2{border-bottom:1px solid #ddd;padding-bottom:4px}"
              "table{border-collapse:collapse;margin:8px 0}td,th{border:1px solid #ccc;padding:4px 8px;font-size:13px}"
              "th{background:#f3f4f6}")
    return f"<!DOCTYPE html><html lang='pt-BR'><meta charset='utf-8'><style>{estilo}</style><body>{corpo}</body></html>"


def _inline(s: str) -> str:
    import re
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"_(.+?)_", r"<i>\1</i>", s)
    return re.sub(r"\[(.+?)\]\((.+?)\)", r"<a href='\2'>\1</a>", s)


# --------------------------------------------------------------------------- envio
def enviar_email(assunto: str, texto: str, html: str) -> bool:
    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    user, pwd, dest = os.getenv("SMTP_USER"), os.getenv("SMTP_PASS"), os.getenv("EMAIL_PARA")
    if not (user and pwd and dest):
        return False
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = assunto, user, dest
    msg.set_content(texto)
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP_SSL(host, int(os.getenv("SMTP_PORT", "465"))) as s:
        s.login(user, pwd)
        s.send_message(msg)
    return True


def enviar_telegram(texto: str) -> bool:
    token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return False
    import urllib.parse
    import urllib.request
    dados = urllib.parse.urlencode({"chat_id": chat, "text": texto[:4000],
                                    "disable_web_page_preview": "true"}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", dados, timeout=30)
    return True


# --------------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(BASE / "config.toml"))
    ap.add_argument("--rapido", action="store_true", help="poucas buscas, para teste")
    ap.add_argument("--relatorio", action="store_true", help="não coleta; só refaz o relatório")
    ap.add_argument("--sem-envio", action="store_true", help="não envia e-mail/Telegram")
    ap.add_argument("--somente", nargs="+", metavar="TIPO",
                    help="roda só estes tipos de busca (ex.: europa oriente_medio via_eua qualquer)")
    args = ap.parse_args()

    cfg = tomllib.loads(Path(args.config).read_text(encoding="utf-8"))
    pax = cfg["viagem"]["adultos"] + cfg["viagem"]["criancas"]
    con = conectar()
    agora = datetime.now(BRT)

    if not args.relatorio:
        buscas = montar_buscas(cfg, rapido=args.rapido)
        if args.somente:
            buscas = [b for b in buscas if b.tipo in args.somente]
        print(f"Executando {len(buscas)} buscas...")
        total = 0
        for i, b in enumerate(buscas, 1):
            ofs = executar_busca(b, cfg)
            # filtro "via EUA": só guarda como via_eua o que realmente conecta nos EUA
            if b.tipo == "via_eua":
                ofs = [o for o in ofs if o.via_eua]
            gravar(con, ofs, pax, agora)
            total += len(ofs)
            menor = min((o.preco_total for o in ofs), default=None)
            print(f"  [{i}/{len(buscas)}] {b.chave}: {len(ofs)} ofertas" + (f", menor {brl(menor)}" if menor else ""))
            time.sleep(cfg.get("execucao", {}).get("pausa_segundos", 4))
        print(f"{total} ofertas gravadas.")

    dia = con.execute("SELECT MAX(dia) d FROM cotacoes").fetchone()["d"]
    if not dia:
        sys.exit("Nenhuma cotação no banco ainda.")
    assunto, texto, html = montar_relatorio(con, cfg, dia)
    REL_DIR.mkdir(exist_ok=True)
    (REL_DIR / f"{dia}.md").write_text(texto, encoding="utf-8")
    (REL_DIR / f"{dia}.html").write_text(html, encoding="utf-8")
    (REL_DIR / "ultimo.md").write_text(texto, encoding="utf-8")
    (REL_DIR / "ultimo.html").write_text(html, encoding="utf-8")
    print("\n" + texto)

    if not args.sem_envio:
        if enviar_email(assunto, texto, html):
            print("\nE-mail enviado.")
        if enviar_telegram(f"{assunto}\n\n{texto}"):
            print("Telegram enviado.")


if __name__ == "__main__":
    main()
