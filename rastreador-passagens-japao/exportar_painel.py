#!/usr/bin/env python3
"""Exporta o histórico (melhor oferta por busca, por dia e por região de conexão: EUA, Canadá, Europa, Oriente Médio...) para o painel web.

Gera dados/painel.json no formato {rows, meta}, que é o arquivo anexado ao painel.
"""
import json
import sqlite3
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB = BASE / "dados" / "historico.sqlite"
OUT = BASE / "dados" / "painel.json"

SQL = """
SELECT c.dia, c.chave, c.tipo, c.origem, c.destino, c.volta_de, c.data_ida, c.data_volta,
       c.preco_total, c.preco_pp, c.cias, c.rota, c.paradas, c.duracao_min, c.via_eua, c.url, c.trechos, COALESCE(c.regiao, '') AS regiao
FROM cotacoes c
JOIN (SELECT dia, chave, COALESCE(regiao, '') rg, MIN(preco_total) m FROM cotacoes GROUP BY dia, chave, rg) b
  ON b.dia = c.dia AND b.chave = c.chave AND b.rg = COALESCE(c.regiao, '') AND b.m = c.preco_total
GROUP BY c.dia, c.chave, COALESCE(c.regiao, '')
ORDER BY c.dia, c.chave, COALESCE(c.regiao, '')
"""


def main() -> None:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = []
    for r in con.execute(SQL):
        d = dict(r)
        d["id"] = f"{d['dia']}|{d['chave']}|{d['regiao']}"
        d["via_eua"] = bool(d["via_eua"])
        rows.append(d)
    codigo = Path(__file__).read_text(encoding="utf-8")
    meta = [
        {"label": "exportar_painel.py", "value": codigo, "type": "code", "lang": "python"},
        {"label": "Entrada", "value": "dados/historico.sqlite (coletado por rastreador.py no Google Flights)"},
    ]
    OUT.write_text(json.dumps({"rows": rows, "meta": meta}, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} linhas -> {OUT}")


if __name__ == "__main__":
    main()
