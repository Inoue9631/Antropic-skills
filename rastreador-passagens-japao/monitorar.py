#!/usr/bin/env python3
"""Roda todos os monitoramentos salvos no app, grava o histórico e manda o resumo por e-mail.

Agende para rodar uma vez por dia (Agendador de Tarefas no Windows, cron no Mac/Linux).
E-mail opcional: defina SMTP_USER, SMTP_PASS (senha de app do Gmail) e EMAIL_PARA.
"""
from __future__ import annotations

import motor
from rastreador import enviar_email, md_para_html


def brl(v) -> str:
    if v is None:
        return "-"
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def main() -> None:
    mons = motor.carregar_monitoramentos()
    if not mons:
        print("Nenhum monitoramento salvo. Salve um na aba Monitoramento do app.")
        return
    linhas = ["# Monitoramento de passagens", ""]
    destaque = ""
    for nome, cfg in mons.items():
        p = motor.Parametros(**cfg["parametros"])
        print(f"{nome}: {len(p.combinacoes())} combinações")
        ofertas, falhas = motor.buscar(p, lambda n, t, r: print(f"  {n}/{t} {r}", flush=True))
        motor.gravar(nome, p, ofertas)
        extras = motor.executar_estrategias(p, ofertas, lambda n, t, r: print(f"  estratégia {n}/{t} {r}", flush=True))
        comp = motor.comparar_estrategias(p, ofertas, extras)
        hist = motor.historico(nome)
        linhas.append(f"## {nome}")
        linhas.append(p.descricao())
        if not ofertas:
            linhas.append("_Sem ofertas hoje._\n")
            continue
        m = ofertas[0]
        alvo_total = cfg.get("alvo_pp", 0) * p.pax_total
        anterior = hist[-2]["menor_total"] if len(hist) >= 2 else None
        minimo = min(h["menor_total"] for h in hist)
        sinal = ("COMPRAR" if alvo_total and m["preco_total"] <= alvo_total else
                 "ATENÇÃO" if anterior and m["preco_total"] < min(h["menor_total"] for h in hist[:-1]) else
                 "MONITORAR")
        linhas += [
            f"**{brl(m['preco_total'])}** no total ({brl(m['preco_pp'])} por pessoa) · **{sinal}**",
            f"- {m['cias']} · conexão {m['conexao']} · ida {m['ida']} · volta {m['volta'] or '-'}",
            f"- Rota de ida: {m['rota_ida']}",
            f"- Coleta anterior: {brl(anterior) if anterior else '-'} · menor já visto: {brl(minimo)}",
            f"- [Abrir no Google Flights]({m['link']})",
            f"- {len(falhas)} combinação(ões) sem resposta" if falhas else "",
            "",
            "| Estratégia | Total | vs. bilhete único | Como montar |",
            "|---|---|---|---|",
            *[f"| {c['estrategia']} | {brl(c['preco_total'])} | {brl(c['vs_bilhete_unico'])} | {c['detalhe']} |" for c in comp],
            *[f"- Teste do balde {b['destino']} {b['ida']}: 1 passageiro {brl(b['um_passageiro'])} × média "
              f"{brl(b['media_familia'])} → {b['acao']}" for b in extras.get("balde", [])],
            "",
        ]
        destaque = destaque or f"{nome}: {brl(m['preco_total'])} ({sinal})"
    texto = "\n".join(linhas)
    print("\n" + texto)
    if enviar_email(f"[Passagens] {destaque}", texto, md_para_html(texto)):
        print("E-mail enviado.")


if __name__ == "__main__":
    main()
