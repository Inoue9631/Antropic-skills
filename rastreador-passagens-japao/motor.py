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
