#!/usr/bin/env python3
"""Posicao vendida (short interest) quinzenal das acoes de acoes_eua.txt, pela API publica da FINRA
(consolidatedShortInterest). Grava data/short_interest.csv: data de liquidacao, ticker, acoes vendidas,
volume medio diario e dias para zerar (days to cover). Rebaixa tudo a cada execucao (arquivo pequeno)."""
import os, sys, time, json
import pandas as pd, requests
import functools
print = functools.partial(print, flush=True)
URL = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
H = {"Accept": "application/json", "Content-Type": "application/json", "User-Agent": "pbj-scanner research"}
tick = [l.strip() for l in open("acoes_eua.txt") if l.strip() and not l.startswith("#")]
simb = {t.replace("-", "."): t for t in tick}
simb.update({t.replace("-", ""): t for t in tick if "-" in t}); simb.update({t.replace("-", "/"): t for t in tick if "-" in t})
def pagina(valores, off):
    corpo = {"limit": 5000, "offset": off, "domainFilters": [{"fieldName": "symbolCode", "values": valores}]}
    for k in range(4):
        r = requests.post(URL, headers=H, data=json.dumps(corpo), timeout=120)
        if r.status_code == 204: return []
        if r.status_code == 200: return r.json() if r.text.strip() else []
        if r.status_code in (429, 500, 502, 503): time.sleep(10 * (k + 1)); continue
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    raise RuntimeError("sem resposta")
def main():
    os.makedirs("data", exist_ok=True)
    L = list(simb); linhas = []
    for i in range(0, len(L), 20):
        grupo, off = L[i:i + 20], 0
        while True:
            p = pagina(grupo, off); linhas += p; print(grupo[0], "...", len(p), "linhas")
            if len(p) < 5000: break
            off += 5000
        time.sleep(1)
    if not linhas:
        r = requests.post(URL, headers=H, data=json.dumps({"limit": 3}), timeout=120)
        print("teste sem filtro: HTTP", r.status_code, r.text[:600])
        sys.exit("FINRA nao devolveu linhas para as acoes da lista")
    d = pd.DataFrame(linhas)
    print("colunas:", list(d.columns))
    pega = lambda *n: next((d[c] for c in n if c in d), None)
    out = pd.DataFrame({"data": pd.to_datetime(pega("settlementDate"), errors="coerce").dt.date,
        "ticker": pega("symbolCode").map(simb), "vendidas": pega("currentShortPositionQuantity"),
        "anterior": pega("previousShortPositionQuantity"), "volume_medio": pega("averageDailyVolumeQuantity"),
        "dias_para_zerar": pega("daysToCoverQuantity"), "mercado": pega("marketClassCode")})
    out = out.dropna(subset=["data", "ticker"]).drop_duplicates(["data", "ticker"]).sort_values(["ticker", "data"])
    out.to_csv("data/short_interest.csv", index=False)
    print(f"gravado data/short_interest.csv: {len(out)} linhas, {out.ticker.nunique()} acoes, de {out.data.min()} a {out.data.max()}")
    falta = sorted(set(tick) - set(out.ticker)); print("sem dado:", " ".join(falta) or "nenhum")
main()
