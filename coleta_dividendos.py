"""Dividendos de REITs e FIIs (data/dividendos.csv), para dividend yield no relatorio tecnico."""
import os
import pandas as pd

REITS = """O VNQ XLRE IIPR WPC STAG PLD GTY GLPI EXR EQIX DLR CUBE CHCT ARE AMT AFCG NSA
VSLH11.SA VILG11.SA RECR11.SA RBVA11.SA LVBI11.SA KNCR11.SA KIVO11.SA HGRU11.SA HCTR11.SA CXTL11.SA CXCO11.SA
CXCI11.SA CXAG11.SA CPTS11.SA BRCO11.SA""".split()

def dividendos():
    import yfinance as yf
    linhas = []
    for t in REITS:
        try:
            h = yf.Ticker(t).history(period="2y", auto_adjust=False)
            d = h[h["Dividends"] > 0]["Dividends"]
            for dia, v in d.items():
                linhas.append({"yf": t, "date": str(dia.date()), "dividendo": round(float(v), 6), "close": round(float(h["Close"].loc[dia]), 4)})
            if len(h): linhas.append({"yf": t, "date": str(h.index[-1].date()), "dividendo": 0.0, "close": round(float(h["Close"].iloc[-1]), 4)})
        except Exception as e:
            print("dividendo falhou", t, e)
    if linhas:
        os.makedirs("data", exist_ok=True)
        pd.DataFrame(linhas).to_csv("data/dividendos.csv", index=False)
    print("dividendos:", len(linhas), "linhas")

if __name__ == "__main__":
    dividendos()
