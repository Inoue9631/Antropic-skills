"""Motor de busca de passagens usado pelo app (app.py) e pelo monitoramento diário (monitorar.py).

Consulta o Google Flights pela biblioteca fast-flights, gera as combinações de datas flexíveis,
classifica a região da conexão e grava o histórico em SQLite.
"""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from fast_flights import FlightQuery, Passengers, create_query, get_flights

BASE = Path(__file__).resolve().parent
DB_APP = BASE / "dados" / "app_historico.sqlite"
MONITORAMENTOS = BASE / "dados" / "monitoramentos.json"
BRT = timezone(timedelta(hours=-3))

# --------------------------------------------------------------------------- referências
HUBS_REGIAO = {
    "EUA": ["DFW", "IAH", "ATL", "JFK", "EWR", "ORD", "LAX", "SFO", "MIA", "SEA", "DTW", "IAD"],
    "Canadá": ["YYZ", "YUL", "YVR"],
    "Europa": ["LHR", "CDG", "FRA", "AMS", "MAD", "LIS", "IST", "MUC", "ZRH", "FCO", "HEL"],
    "Oriente Médio": ["DXB", "DOH", "AUH"],
}

AEROPORTOS_REGIAO = {
    "EUA": {"ATL", "BOS", "CLT", "DEN", "DFW", "DTW", "EWR", "FLL", "HNL", "IAD", "IAH", "JFK", "LAS",
            "LAX", "MCO", "MIA", "MSP", "ORD", "PHL", "PHX", "SEA", "SFO", "SLC", "TPA", "SAN", "PDX",
            "AUS", "BWI"},
    "Canadá": {"YYZ", "YUL", "YVR", "YYC", "YEG", "YOW"},
    "Europa": {"LHR", "LGW", "CDG", "ORY", "FRA", "MUC", "AMS", "MAD", "BCN", "LIS", "OPO", "FCO", "MXP",
               "ZRH", "GVA", "VIE", "BRU", "CPH", "ARN", "OSL", "HEL", "IST", "SAW", "DUB", "WAW", "PRG"},
    "Oriente Médio": {"DXB", "DOH", "AUH", "JED", "RUH", "AMM", "BAH", "MCT", "KWI"},
}

COMPANHIAS = {
    "American Airlines (AA)": "AA", "United (UA)": "UA", "Delta (DL)": "DL", "JAL (JL)": "JL",
    "ANA (NH)": "NH", "Air Canada (AC)": "AC", "Qatar Airways (QR)": "QR", "Emirates (EK)": "EK",
    "Etihad (EY)": "EY", "Turkish Airlines (TK)": "TK", "Air France (AF)": "AF", "KLM (KL)": "KL",
    "Lufthansa (LH)": "LH", "SWISS (LX)": "LX", "Iberia (IB)": "IB", "British Airways (BA)": "BA",
    "LATAM (LA)": "LA", "Ethiopian (ET)": "ET", "Korean Air (KE)": "KE", "Copa (CM)": "CM",
    "Aliança Oneworld": "ONEWORLD", "Aliança Star Alliance": "STAR_ALLIANCE", "Aliança SkyTeam": "SKYTEAM",
}

CLASSES = {"Econômica": "economy", "Premium Economy": "premium-economy", "Executiva": "business",
           "Primeira": "first"}


def regiao_conexao(pontos: list[str]) -> str:
    for p in pontos:
        for nome, conj in AEROPORTOS_REGIAO.items():
            if p in conj:
                return nome
    return "Outra" if pontos else "Direto"


def codigos(texto: str) -> list[str]:
    """'gru, vcp' -> ['GRU', 'VCP']"""
    return [c.strip().upper() for c in texto.replace(";", ",").split(",") if c.strip()]


# --------------------------------------------------------------------------- parâmetros
@dataclass
class Parametros:
    origens: list[str]
    destinos: list[str]
    data_ida: str
    data_volta: str | None = None          # None = só ida
    flex_ida_antes: int = 0
    flex_ida_depois: int = 0
    flex_volta_antes: int = 0
    flex_volta_depois: int = 0
    adultos: int = 2
    criancas: int = 0
    bebes_colo: int = 0
    crianca_como_adulto: bool = True
    classe: str = "economy"
    max_paradas: int = 2
    regiao: str | None = None              # None = qualquer conexão
    companhias: list[str] = field(default_factory=list)
    max_duracao_h: int = 42
    volta_limite: str | None = None        # não buscar volta depois desta data (ex.: trabalho)
    moeda: str = "BRL"
    # Estratégias de viajante profissional (ver ANALISE_TECNICAS.md)
    estrategias: list[str] = field(default_factory=lambda: ["dois_so_ida", "balde", "custo_real"])
    grupos_posicionamento: list[str] = field(default_factory=list)
    margem_posicionamento: int = 1
    cambio_rs_por_iene: float = 0.036

    @property
    def pax_total(self) -> int:
        return self.adultos + self.criancas

    def combinacoes(self) -> list[tuple[str, str, str, str | None]]:
        def janela(base: str, antes: int, depois: int) -> list[str]:
            d0 = date.fromisoformat(base)
            return [(d0 + timedelta(days=k)).isoformat() for k in range(-antes, depois + 1)]

        idas = janela(self.data_ida, self.flex_ida_antes, self.flex_ida_depois)
        voltas: list[str | None] = [None]
        if self.data_volta:
            voltas = janela(self.data_volta, self.flex_volta_antes, self.flex_volta_depois)
            if self.volta_limite:
                voltas = [v for v in voltas if v <= self.volta_limite]
        combos = []
        for o in self.origens:
            for d in self.destinos:
                for i in idas:
                    for v in voltas:
                        if v is None or v > i:
                            combos.append((o, d, i, v))
        return combos

    def descricao(self) -> str:
        datas = f"{self.data_ida}" + (f" a {self.data_volta}" if self.data_volta else " (só ida)")
        return f"{'/'.join(self.origens)} → {'/'.join(self.destinos)} · {datas}"


# --------------------------------------------------------------------------- busca
def _passageiros(p: Parametros) -> Passengers:
    if p.crianca_como_adulto:
        return Passengers(adults=p.adultos + p.criancas, infants_on_lap=p.bebes_colo)
    return Passengers(adults=p.adultos, children=p.criancas, infants_on_lap=p.bebes_colo)


def _query(p: Parametros, o: str, d: str, ida: str, volta: str | None):
    conex = HUBS_REGIAO.get(p.regiao) if p.regiao else None
    cias = p.companhias or None
    kw = dict(connecting_airports=conex, airlines=cias, max_duration_minutes=p.max_duracao_h * 60)
    voos = [FlightQuery(date=ida, from_airport=o, to_airport=d, **kw)]
    if volta:
        voos.append(FlightQuery(date=volta, from_airport=d, to_airport=o, **kw))
    return create_query(flights=voos, trip="round-trip" if volta else "one-way", seat=p.classe,
                        passengers=_passageiros(p), currency=p.moeda, language="pt-BR",
                        max_stops=p.max_paradas)


def buscar(p: Parametros, progresso: Callable[[int, int, str], None] | None = None,
           tentativas: int = 3, pausa: float = 3.0) -> tuple[list[dict], list[str]]:
    """Executa todas as combinações. Retorna (ofertas, falhas)."""
    combos = p.combinacoes()
    ofertas, falhas = [], []
    for n, (o, d, ida, volta) in enumerate(combos, 1):
        rotulo = f"{o}→{d} {ida}" + (f" / {volta}" if volta else "")
        if progresso:
            progresso(n, len(combos), rotulo)
        q = _query(p, o, d, ida, volta)
        res = None
        for t in range(tentativas):
            try:
                res = get_flights(q)
                break
            except Exception:
                time.sleep(pausa + 2 * t)
        if res is None:
            falhas.append(rotulo)
            continue
        for f in res:
            if not f.price:
                continue
            trechos = [{
                "de": s.from_airport.code, "para": s.to_airport.code,
                "saida": "%04d-%02d-%02d %02d:%02d" % (*s.departure.date, *s.departure.time),
                "chegada": "%04d-%02d-%02d %02d:%02d" % (*s.arrival.date, *s.arrival.time),
                "duracao": s.duration,
            } for s in f.flights]
            pontos = [t["para"] for t in trechos[:-1]]
            regiao = regiao_conexao(pontos)
            if p.regiao and regiao != p.regiao:
                continue
            total = int(f.price)
            ofertas.append({
                "origem": o, "destino": d, "ida": ida, "volta": volta or "",
                "preco_total": total, "preco_pp": round(total / max(p.pax_total, 1)),
                "cias": ", ".join(f.airlines), "conexao": regiao,
                "rota_ida": " > ".join([trechos[0]["de"]] + [t["para"] for t in trechos]) if trechos else "",
                "paradas": len(pontos), "duracao_ida_min": sum(t["duracao"] for t in trechos),
                "saida_ida": trechos[0]["saida"] if trechos else "",
                "chegada_ida": trechos[-1]["chegada"] if trechos else "",
                "link": q.url(), "trechos": json.dumps(trechos, ensure_ascii=False),
            })
        time.sleep(pausa)
    ofertas.sort(key=lambda r: (r["preco_total"], r["duracao_ida_min"]))
    return ofertas, falhas


# --------------------------------------------------------------------------- histórico
SCHEMA = """
CREATE TABLE IF NOT EXISTS resultados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    coletado_em TEXT, dia TEXT, busca TEXT, parametros TEXT,
    origem TEXT, destino TEXT, ida TEXT, volta TEXT,
    preco_total INTEGER, preco_pp INTEGER, cias TEXT, conexao TEXT, rota_ida TEXT,
    paradas INTEGER, duracao_ida_min INTEGER, link TEXT
);
CREATE INDEX IF NOT EXISTS ix_busca ON resultados(busca, dia);
"""


def conectar() -> sqlite3.Connection:
    DB_APP.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_APP)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def gravar(nome_busca: str, p: Parametros, ofertas: list[dict], por_combinacao: int = 3) -> None:
    """Grava as melhores ofertas de cada combinação (para o histórico não crescer demais)."""
    agora = datetime.now(BRT)
    vistos: dict[tuple, int] = {}
    linhas = []
    for r in ofertas:
        k = (r["origem"], r["destino"], r["ida"], r["volta"])
        vistos[k] = vistos.get(k, 0) + 1
        if vistos[k] > por_combinacao:
            continue
        linhas.append((agora.isoformat(timespec="seconds"), agora.date().isoformat(), nome_busca,
                       json.dumps(asdict(p), ensure_ascii=False), r["origem"], r["destino"], r["ida"],
                       r["volta"], r["preco_total"], r["preco_pp"], r["cias"], r["conexao"], r["rota_ida"],
                       r["paradas"], r["duracao_ida_min"], r["link"]))
    with conectar() as con:
        con.executemany("""INSERT INTO resultados (coletado_em, dia, busca, parametros, origem, destino, ida, volta,
            preco_total, preco_pp, cias, conexao, rota_ida, paradas, duracao_ida_min, link)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", linhas)


def historico(nome_busca: str) -> list[dict]:
    with conectar() as con:
        return [dict(r) for r in con.execute(
            "SELECT dia, MIN(preco_total) AS menor_total, MIN(preco_pp) AS menor_pp FROM resultados "
            "WHERE busca=? GROUP BY dia ORDER BY dia", (nome_busca,))]


# --------------------------------------------------------------------------- monitoramentos
def carregar_monitoramentos() -> dict[str, dict]:
    if MONITORAMENTOS.exists():
        return json.loads(MONITORAMENTOS.read_text(encoding="utf-8"))
    return {}


def salvar_monitoramento(nome: str, p: Parametros, alvo_pp: int) -> None:
    dados = carregar_monitoramentos()
    dados[nome] = {"parametros": asdict(p), "alvo_pp": alvo_pp}
    MONITORAMENTOS.parent.mkdir(parents=True, exist_ok=True)
    MONITORAMENTOS.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def remover_monitoramento(nome: str) -> None:
    dados = carregar_monitoramentos()
    dados.pop(nome, None)
    MONITORAMENTOS.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


# =========================================================================== estratégias avançadas
# Traslado até Tóquio a partir de cada aeroporto, em ienes por adulto e por sentido (estimativas;
# criança paga metade nos trens JR). Usado para comparar o CUSTO REAL entre aeroportos de chegada.
TRASLADO_IENES = {"HND": 500, "NRT": 3070, "KIX": 14500, "ITM": 14500, "NGO": 11000, "FUK": 23000}

HUBS_POSICIONAMENTO = {
    "Costa Oeste EUA/Canadá (ZIPAIR, JAL, ANA)": {"hubs": ["LAX", "SFO", "IAH", "YVR"], "lado": "destino"},
    "Ásia (low-cost Peach, Zipair, coreanas)": {"hubs": ["ICN", "TPE", "HKG"], "lado": "destino"},
    "Vizinhos sul-americanos (origem alternativa)": {"hubs": ["SCL", "EZE", "LIM", "BOG"], "lado": "origem"},
}


def _so_ida(p: Parametros, o: str, d: str, dia: str, pax: Passengers | None = None):
    conex = HUBS_REGIAO.get(p.regiao) if p.regiao else None
    q = create_query(
        flights=[FlightQuery(date=dia, from_airport=o, to_airport=d, connecting_airports=conex,
                             airlines=p.companhias or None, max_duration_minutes=p.max_duracao_h * 60)],
        trip="one-way", seat=p.classe, passengers=pax or _passageiros(p), currency=p.moeda,
        language="pt-BR", max_stops=p.max_paradas)
    return q


def _consultar(q, tentativas: int = 3, pausa: float = 3.0):
    for t in range(tentativas):
        try:
            r = get_flights(q)
            time.sleep(pausa)
            return r
        except Exception:
            time.sleep(pausa + 2 * t)
    return None


def _melhor(res) -> dict | None:
    if not res:
        return None
    validos = [f for f in res if f.price]
    if not validos:
        return None
    f = min(validos, key=lambda x: x.price)
    rota = [f.flights[0].from_airport.code] + [s.to_airport.code for s in f.flights] if f.flights else []
    return {"preco": int(f.price), "cias": ", ".join(f.airlines), "rota": " > ".join(rota),
            "conexao": regiao_conexao(rota[1:-1])}


def _rs(v) -> str:
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def custo_traslado(p: Parametros, destino: str, cambio_rs_por_iene: float) -> int:
    """Custo extra (R$) de ir e voltar entre o aeroporto e Tóquio, para a família."""
    ienes = TRASLADO_IENES.get(destino, 0)
    pessoas = p.adultos + 0.5 * p.criancas
    return round(ienes * pessoas * 2 * cambio_rs_por_iene)


def dois_so_ida(p: Parametros, progresso=None) -> list[dict]:
    """'Hacker fare': melhor só-ida na ida + melhor só-ida na volta, em companhias que podem ser diferentes.
    Custa (nº datas de ida + nº datas de volta) buscas, em vez do produto das duas."""
    if not p.data_volta:
        return []
    combos = p.combinacoes()
    idas = sorted({(o, d, i) for o, d, i, _ in combos})
    voltas = sorted({(o, d, v) for o, d, _, v in combos})
    total = len(idas) + len(voltas)
    ida_res, volta_res = {}, {}
    for n, (o, d, i) in enumerate(idas, 1):
        if progresso:
            progresso(n, total, f"só ida {o}→{d} {i}")
        ida_res[(o, d, i)] = _melhor(_consultar(_so_ida(p, o, d, i)))
    for n, (o, d, v) in enumerate(voltas, len(idas) + 1):
        if progresso:
            progresso(n, total, f"só volta {d}→{o} {v}")
        volta_res[(o, d, v)] = _melhor(_consultar(_so_ida(p, d, o, v)))
    linhas = []
    for o, d, i, v in combos:
        a, b = ida_res.get((o, d, i)), volta_res.get((o, d, v))
        if a and b:
            linhas.append({"estrategia": "Dois bilhetes só de ida", "origem": o, "destino": d, "ida": i,
                           "volta": v, "preco_total": a["preco"] + b["preco"],
                           "detalhe": f"Ida {a['cias']} ({a['rota']}) {_rs(a['preco'])} + volta {b['cias']} ({b['rota']}) {_rs(b['preco'])}",
                           "risco": "Baixo: cada sentido é um bilhete; um atraso na ida não cancela a volta."})
    return sorted(linhas, key=lambda r: r["preco_total"])


def teste_balde(p: Parametros, ofertas: list[dict], n: int = 3, progresso=None) -> list[dict]:
    """Mesmo par de datas com 1 adulto: revela quando a classe tarifária barata tem menos lugares que o grupo."""
    vistos, linhas = [], []
    for r in ofertas:
        k = (r["origem"], r["destino"], r["ida"], r["volta"])
        if k not in vistos:
            vistos.append(k)
        if len(vistos) >= n:
            break
    for j, (o, d, i, v) in enumerate(vistos, 1):
        if progresso:
            progresso(j, len(vistos), f"balde {o}→{d} {i}")
        um = Passengers(adults=1)
        voos = [FlightQuery(date=i, from_airport=o, to_airport=d, max_duration_minutes=p.max_duracao_h * 60,
                            airlines=p.companhias or None,
                            connecting_airports=HUBS_REGIAO.get(p.regiao) if p.regiao else None)]
        if v:
            voos.append(FlightQuery(date=v, from_airport=d, to_airport=o, max_duration_minutes=p.max_duracao_h * 60,
                                    airlines=p.companhias or None,
                                    connecting_airports=HUBS_REGIAO.get(p.regiao) if p.regiao else None))
        q = create_query(flights=voos, trip="round-trip" if v else "one-way", seat=p.classe, passengers=um,
                         currency=p.moeda, language="pt-BR", max_stops=p.max_paradas)
        m = _melhor(_consultar(q))
        familia = min((r["preco_pp"] for r in ofertas if (r["origem"], r["destino"], r["ida"], r["volta"]) == (o, d, i, v)),
                      default=None)
        if m and familia:
            dif = round((familia - m["preco"]) / familia * 100)
            linhas.append({"origem": o, "destino": d, "ida": i, "volta": v, "um_passageiro": m["preco"],
                           "media_familia": familia, "um_mais_barato_pct": dif, "cias_1pax": m["cias"],
                           "acao": "Dividir em 2 reservas no mesmo voo" if dif >= 8 else "Manter reserva única"})
    return linhas


def posicionamento(p: Parametros, datas: list[tuple[str, str]], grupos: list[str], margem: int = 1,
                   progresso=None) -> list[dict]:
    """Bilhetes separados com um hub: origem↔hub + hub↔destino.
    lado 'destino' (ex.: LAX, ICN): GRU→hub no dia da ida, hub→Japão 'margem' dias depois.
    lado 'origem' (ex.: SCL): GRU→hub 'margem' dias antes, hub→Japão no dia da ida.
    Na volta, Japão→hub na data de volta e hub→GRU 'margem' dias depois."""
    if not p.data_volta:
        return []
    tarefas = []
    for g in grupos:
        cfg = HUBS_POSICIONAMENTO[g]
        for h in cfg["hubs"]:
            for i, v in datas:
                for o in p.origens:
                    for d in p.destinos:
                        tarefas.append((g, cfg["lado"], h, o, d, i, v))
    linhas = []
    for n, (g, lado, h, o, d, i, v) in enumerate(tarefas, 1):
        if progresso:
            progresso(n, len(tarefas), f"posicionamento {h} ({o}→{d} {i})")
        di = date.fromisoformat(i)
        a_ida = (di - timedelta(days=margem if lado == "origem" else 0)).isoformat()
        b_ida = (di + timedelta(days=0 if lado == "origem" else margem)).isoformat()
        a_volta = (date.fromisoformat(v) + timedelta(days=margem)).isoformat()
        qa = create_query(flights=[FlightQuery(date=a_ida, from_airport=o, to_airport=h),
                                   FlightQuery(date=a_volta, from_airport=h, to_airport=o)],
                          trip="round-trip", seat=p.classe, passengers=_passageiros(p), currency=p.moeda,
                          language="pt-BR", max_stops=1)
        qb = create_query(flights=[FlightQuery(date=b_ida, from_airport=h, to_airport=d,
                                               airlines=p.companhias or None),
                                   FlightQuery(date=v, from_airport=d, to_airport=h, airlines=p.companhias or None)],
                          trip="round-trip", seat=p.classe, passengers=_passageiros(p), currency=p.moeda,
                          language="pt-BR", max_stops=1)
        a, b = _melhor(_consultar(qa)), _melhor(_consultar(qb))
        if a and b:
            linhas.append({"estrategia": f"Posicionamento via {h}", "grupo": g, "origem": o, "destino": d,
                           "ida": i, "volta": v, "preco_total": a["preco"] + b["preco"],
                           "detalhe": f"{o}↔{h} {a['cias']} {_rs(a['preco'])} + {h}↔{d} {b['cias']} {_rs(b['preco'])}",
                           "risco": f"Alto: bilhetes separados, recheque de malas, {margem} dia(s) de margem, "
                                    "documentos do país do hub (visto EUA, eTA Canadá, K-ETA Coreia etc.)."})
    return sorted(linhas, key=lambda r: r["preco_total"])


def milhas_equivalente(milhas_trecho: int, taxas_trecho: float, preco_milheiro: float, pessoas: int,
                       trechos: int = 2) -> float:
    """Custo em R$ de emitir com milhas: milhas x preço do milheiro + taxas, para todos."""
    return (milhas_trecho / 1000 * preco_milheiro + taxas_trecho) * trechos * pessoas


def executar_estrategias(p: Parametros, ofertas: list[dict], progresso=None) -> dict:
    """Roda as estratégias marcadas em p.estrategias. Retorna um dicionário com o resultado de cada uma."""
    out: dict = {}
    if "dois_so_ida" in p.estrategias and p.data_volta:
        out["dois_so_ida"] = dois_so_ida(p, progresso)
    if "balde" in p.estrategias and ofertas:
        out["balde"] = teste_balde(p, ofertas, progresso=progresso)
    if p.grupos_posicionamento and p.data_volta:
        datas = [(p.data_ida, p.data_volta)]
        if ofertas and (ofertas[0]["ida"], ofertas[0]["volta"]) not in datas:
            datas.append((ofertas[0]["ida"], ofertas[0]["volta"]))
        out["posicionamento"] = posicionamento(p, datas, p.grupos_posicionamento, p.margem_posicionamento, progresso)
    return out


def comparar_estrategias(p: Parametros, ofertas: list[dict], extras: dict) -> list[dict]:
    """Uma linha por estratégia com o melhor total, para comparar com o bilhete único."""
    linhas = []
    if ofertas:
        m = ofertas[0]
        linhas.append({"estrategia": "Bilhete único ida e volta", "preco_total": m["preco_total"],
                       "ida": m["ida"], "volta": m["volta"], "detalhe": f"{m['cias']} · {m['rota_ida']}",
                       "risco": "Baixo: a companhia protege as conexões."})
        if "custo_real" in p.estrategias:
            reais = sorted(({**r, "real": r["preco_total"] + custo_traslado(p, r["destino"], p.cambio_rs_por_iene)}
                            for r in ofertas), key=lambda r: r["real"])
            r = reais[0]
            linhas.append({"estrategia": f"Custo real com traslado (chegada {r['destino']})", "preco_total": r["real"],
                           "ida": r["ida"], "volta": r["volta"],
                           "detalhe": f"{r['cias']} {_rs(r['preco_total'])} + traslado até Tóquio ida e volta {_rs(r['real'] - r['preco_total'])}",
                           "risco": "Estimativa de trem/ônibus; ajuste o câmbio."})
    for k in ("dois_so_ida", "posicionamento"):
        if extras.get(k):
            r = extras[k][0]
            linhas.append({kk: r[kk] for kk in ("estrategia", "preco_total", "ida", "volta", "detalhe", "risco")})
    base = linhas[0]["preco_total"] if linhas else None
    for r in linhas:
        r["vs_bilhete_unico"] = r["preco_total"] - base if base else None
    return linhas
