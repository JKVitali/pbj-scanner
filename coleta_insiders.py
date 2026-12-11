#!/usr/bin/env python3
"""Compras e vendas de diretores (insiders) das acoes de acoes_eua.txt, pelos conjuntos trimestrais da SEC
(Insider Transactions Data Sets, formularios 3/4/5). Grava data/insiders.csv e data/insiders_trimestres.txt.
So operacoes no mercado aberto: codigo P (compra) e S (venda). Incremental: rebaixa so os 2 ultimos trimestres
e os que faltam. Os conjuntos saem depois do fim de cada trimestre: o dado mais novo tem ate ~3 meses de atraso."""
import io, os, re, sys, time, zipfile, datetime as dt
import pandas as pd, requests
import functools
print = functools.partial(print, flush=True)
CONTATO = os.environ.get("SEC_EMAIL", "").strip()
if not CONTATO: print("AVISO: segredo SEC_EMAIL ausente; a SEC tende a recusar")
UA = {"User-Agent": f"PBJ Scanner Joelso Vitali {CONTATO or 'jkvitali@users.noreply.github.com'}", "Accept-Encoding": "gzip, deflate", "Host": "www.sec.gov"}
PAGINA = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"
PASTAS = ["/files/structureddata/data/insider-transactions-data-sets/", "/files/datastandardsinnovation/data/insider-transactions-data-sets/"]
LINKS = {}
try:
    html = requests.get(PAGINA, headers=UA, timeout=60).text
    LINKS = {m.group(2): "https://www.sec.gov" + m.group(1) for m in re.finditer(r'href="(/files/[^"]*?/(\d{4}q\d)_form345\.zip)"', html)}
    print("trimestres listados na pagina da SEC:", len(LINKS))
except Exception as e:
    print("pagina da SEC indisponivel:", e)
def urls(q): return [LINKS[q]] if q in LINKS else ["https://www.sec.gov" + p + f"{q}_form345.zip" for p in PASTAS]
OUT, FEITOS, INICIO = "data/insiders.csv", "data/insiders_trimestres.txt", 2016
norm = lambda s: re.sub(r"[^A-Z0-9]", "", str(s).upper())
tick = [l.strip() for l in open("acoes_eua.txt") if l.strip() and not l.startswith("#")]
alvo = {norm(t): t for t in tick}
alvo.update({"BRKA": "BRK-B", "BRKB": "BRK-B", "GOOG": "GOOGL"})
cik = {}
try:
    j = requests.get("https://www.sec.gov/files/company_tickers.json", headers=UA, timeout=60).json()
    for v in j.values():
        if norm(v["ticker"]) in alvo: cik[int(v["cik_str"])] = alvo[norm(v["ticker"])]
    print("CIKs encontrados:", len(cik))
except Exception as e:
    print("sem company_tickers.json:", e)
def trimestres():
    h = dt.date.today(); q = []
    for a in range(INICIO, h.year + 1):
        for t in range(1, 5):
            if dt.date(a, 3 * t, 1) < h.replace(day=1) or (a, t) < (h.year, (h.month - 1) // 3 + 1): q.append(f"{a}q{t}")
    return q
def le(z, nome):
    n = [x for x in z.namelist() if x.upper().endswith(nome)]
    if not n: return None
    return pd.read_csv(z.open(n[0]), sep="\t", dtype=str, low_memory=False, on_bad_lines="skip", encoding_errors="replace")
def um(q):
    r = None
    for u in urls(q):
        for k in range(2):
            r = requests.get(u, headers=UA, timeout=180)
            print(q, "HTTP", r.status_code, len(r.content), "bytes", u.split("/")[-2])
            if r.status_code == 200: break
            if r.status_code == 403: break
            time.sleep(5 * (k + 1))
        if r.status_code == 200: break
        time.sleep(1)
    if r is None or r.status_code != 200: raise RuntimeError(f"HTTP {None if r is None else r.status_code}")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    s, o, t = le(z, "SUBMISSION.TSV"), le(z, "REPORTINGOWNER.TSV"), le(z, "NONDERIV_TRANS.TSV")
    for d in (s, o, t): d.columns = [c.upper() for c in d.columns]
    porcik = pd.to_numeric(s["ISSUERCIK"], errors="coerce").map(lambda x: cik.get(int(x)) if pd.notna(x) else None)
    porsimb = s["ISSUERTRADINGSYMBOL"].map(lambda x: alvo.get(norm(x)))
    s["T"] = porcik.where(porcik.notna(), porsimb).astype(object)
    s = s[s["T"].notna()]
    t = t[t["TRANS_CODE"].isin(["P", "S"]) & t["ACCESSION_NUMBER"].isin(s["ACCESSION_NUMBER"])]
    o = o.groupby("ACCESSION_NUMBER").agg(dono=("RPTOWNERNAME", "first"), dono_cik=("RPTOWNERCIK", "first"),
                                         relacao=("RPTOWNER_RELATIONSHIP", "first"), cargo=("RPTOWNER_TITLE", "first")).reset_index()
    m = t.merge(s[["ACCESSION_NUMBER", "T", "FILING_DATE", "DOCUMENT_TYPE"]], on="ACCESSION_NUMBER").merge(o, on="ACCESSION_NUMBER", how="left")
    f = lambda c: pd.to_datetime(m[c], format="mixed", dayfirst=True, errors="coerce").dt.date
    out = pd.DataFrame({"ticker": m["T"], "data": f("TRANS_DATE"), "entrega": f("FILING_DATE"), "codigo": m["TRANS_CODE"],
        "acoes": pd.to_numeric(m["TRANS_SHARES"], errors="coerce"), "preco": pd.to_numeric(m["TRANS_PRICEPERSHARE"], errors="coerce"),
        "apos": pd.to_numeric(m.get("SHRS_OWND_FOLWNG_TRANS"), errors="coerce"), "direta": m.get("DIRECT_INDIRECT_OWNERSHIP"),
        "dono": m["dono"], "dono_cik": m["dono_cik"], "relacao": m["relacao"], "cargo": m["cargo"], "formulario": m["DOCUMENT_TYPE"],
        "plano_10b5": m.get("TRANS_FORM_TYPE", pd.Series(index=m.index, dtype=str)), "acesso": m["ACCESSION_NUMBER"], "trimestre": q})
    out["valor"] = (out["acoes"] * out["preco"]).round(2)
    return out
def main():
    os.makedirs("data", exist_ok=True)
    feitos = set(open(FEITOS).read().split()) if os.path.exists(FEITOS) else set()
    velho = pd.read_csv(OUT, dtype=str) if os.path.exists(OUT) else pd.DataFrame()
    Q = trimestres(); refazer = [q for q in Q[-2:] if q in feitos] + [q for q in reversed(Q) if q not in feitos]
    novos, ok, erro = [], [], []
    for q in refazer:
        try:
            d = um(q); novos.append(d); ok.append(q); print(q, len(d), "operacoes")
        except Exception as e:
            erro.append(q); print(q, "falhou:", e)
            if len(erro) >= 3 and not ok: print("SEC recusou 3 trimestres seguidos; parando"); break
        time.sleep(0.5)
    if ok:
        base = velho[~velho["trimestre"].isin(ok)] if len(velho) else velho
        tudo = pd.concat([base] + [n.astype(str) for n in novos], ignore_index=True)
        tudo = tudo.drop_duplicates(["acesso", "ticker", "data", "codigo", "acoes", "preco"]).sort_values(["ticker", "data"])
        tudo.to_csv(OUT, index=False)
        open(FEITOS, "w").write("\n".join(sorted(feitos | set(ok))))
        c = tudo[tudo["codigo"] == "P"]
        print(f"gravado {OUT}: {len(tudo)} operacoes, {len(c)} compras, {tudo['ticker'].nunique()} acoes")
    if erro: print("trimestres sem dado:", " ".join(erro))
    if not ok and not len(velho): sys.exit("nenhum trimestre baixado")
main()
