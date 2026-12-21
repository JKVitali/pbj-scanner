"""Checagem automatica: compara os indicadores de fundo calculados pelo pbj-scanner
(data/btc/btc_indicadores.csv, colunas dias_abaixo_custo_lth e lth_sth_ratio, geradas por
btc_indicadores.py) com os numeros que Giovanni Rosa cita em cada nova edicao do "Relatorio
Bitcoin" (Giovanni's Newsletter) sobre a tese de "fundo de ciclo" via MVRV/custo de LTH-STH.

Objetivo: virar um achado padronizado e repetivel nas auditorias do PBJ (auditorias/*.md),
no mesmo espirito das "threads para acompanhamento" ja usadas nesses docs — aqui automatizando
a reconciliacao numerica em vez de so registrar o thread em texto.

NAO roda sozinho contra a internet: os valores citados por Giovanni precisam ser informados
a mao (ou colados de um pequeno JSON), porque a newsletter nao tem API e o texto da edicao e
lido manualmente durante a auditoria. O script so faz a parte mecanica: carregar o CSV mais
recente do scanner, achar a linha da data citada (ou a mais proxima), comparar com tolerancia,
e devolver o texto pronto para colar na secao de achados da auditoria.

Uso:
    python3 checar_fundo_giovanni.py --data 2026-12-14 --dias-abaixo 9 --lth-sth-ratio 1.02
    python3 checar_fundo_giovanni.py --json citado.json
    (citado.json: {"data": "2026-12-14", "dias_abaixo_custo_lth": 9, "lth_sth_ratio": 1.02,
                   "margem_sobre_lth_pct": 1.8, "mvrv_zscore": -0.3})

Qualquer um dos campos citados (dias_abaixo_custo_lth, lth_sth_ratio, margem_sobre_lth_pct,
mvrv_zscore) pode ser omitido se a edicao nao citar aquele numero especifico.

Tolerancias (ajustaveis via --tol-*, servem de ponto de partida, nao sao regra fixa):
  - dias_abaixo_custo_lth: tolerancia 0 dias (e uma contagem inteira; qualquer diferenca e achado)
  - lth_sth_ratio: tolerancia relativa 1%
  - margem_sobre_lth_pct: tolerancia absoluta 1 ponto percentual
  - mvrv_zscore: tolerancia absoluta 0.3

Saida: texto pronto (markdown) para colar na secao de achados da auditoria, com veredito
por campo (bate / diverge, com magnitude) e nota padrao sobre a metodologia (pbj-scanner
usa bitcoin-data.com/bgeometrics; Giovanni pode usar outra fonte on-chain, entao uma
divergencia pequena e esperada e so vira achado de severidade media/alta acima da tolerancia).
"""
import argparse, json, sys
from datetime import datetime, timedelta
import pandas as pd

CSV = "data/btc/btc_indicadores.csv"

CAMPOS = {
    # nome do campo citado -> (coluna no csv, tipo de comparacao, tolerancia default, unidade/rotulo)
    "dias_abaixo_custo_lth": ("dias_abaixo_custo_lth", "abs", 0, "dias"),
    "lth_sth_ratio": ("lth_sth_ratio", "rel_pct", 1.0, "razao"),
    "margem_sobre_lth_pct": ("margem_sobre_lth_pct", "abs", 1.0, "p.p."),
    "mvrv_zscore": ("mvrv_zscore", "abs", 0.3, "pontos de Z-score"),
}


def carregar_csv(caminho=CSV):
    try:
        t = pd.read_csv(caminho)
    except FileNotFoundError:
        print(f"ERRO: {caminho} nao encontrado. Rode btc_indicadores.py antes (ou aponte --csv para outro caminho).", file=sys.stderr)
        sys.exit(1)
    t["data"] = t["data"].astype(str)
    return t.sort_values("data").reset_index(drop=True)


def linha_mais_proxima(t, data_citada, janela_dias=3):
    """Acha a linha com 'data' == data_citada; se faltar (fim de semana, feed atrasado),
    procura a data valida mais proxima dentro da janela e avisa."""
    exata = t[t["data"] == data_citada]
    if not exata.empty:
        return exata.iloc[-1], 0
    alvo = datetime.strptime(data_citada, "%Y-%m-%d")
    candidatas = []
    for _, row in t.iterrows():
        try:
            d = datetime.strptime(row["data"], "%Y-%m-%d")
        except ValueError:
            continue
        delta = abs((d - alvo).days)
        if delta <= janela_dias:
            candidatas.append((delta, row))
    if not candidatas:
        return None, None
    candidatas.sort(key=lambda x: x[0])
    return candidatas[0][1], candidatas[0][0]


def comparar(valor_citado, valor_csv, tipo, tolerancia):
    if valor_csv is None or pd.isna(valor_csv):
        return None, "coluna ausente ou vazia no CSV para esta data"
    if tipo == "abs":
        diff = valor_csv - valor_citado
        bate = abs(diff) <= tolerancia
        detalhe = f"diferenca {diff:+.2f}"
    else:  # rel_pct
        diff_pct = (valor_csv / valor_citado - 1) * 100 if valor_citado else float("nan")
        bate = abs(diff_pct) <= tolerancia
        detalhe = f"diferenca relativa {diff_pct:+.2f}%"
    return bate, detalhe


def checar(data_citada, citados, csv_path=CSV, janela_dias=3):
    t = carregar_csv(csv_path)
    linha, delta = linha_mais_proxima(t, data_citada, janela_dias)
    out = []
    out.append(f"### Checagem automatica — indicadores de fundo vs. Giovanni's Newsletter ({data_citada})")
    out.append("")
    if linha is None:
        out.append(f"- **Não verificável nesta rodada**: data {data_citada} (nem data próxima dentro de "
                    f"{janela_dias} dias) não encontrada em `{csv_path}`. Rodar o pipeline atualizado ou "
                    f"ampliar a janela de busca.")
        return "\n".join(out)
    if delta:
        out.append(f"- Nota: data exata {data_citada} ausente no CSV; usando a linha mais próxima "
                    f"disponível, `{linha['data']}` ({delta} dia(s) de diferença). Tratar achados abaixo "
                    f"com essa ressalva.")
    algum_achado = False
    for campo, valor_citado in citados.items():
        if campo not in CAMPOS:
            out.append(f"- Campo desconhecido '{campo}' ignorado (não mapeado em CAMPOS).")
            continue
        coluna, tipo, tol_default, unidade = CAMPOS[campo]
        valor_csv = linha.get(coluna)
        bate, detalhe = comparar(valor_citado, valor_csv, tipo, tol_default)
        if bate is None:
            out.append(f"- **{campo}**: não verificável — {detalhe}.")
            continue
        if bate:
            out.append(f"- **{campo}**: bate — Giovanni cita {valor_citado} {unidade}, pbj-scanner calcula "
                       f"{valor_csv:.4g} {unidade} em {linha['data']} ({detalhe}, dentro da tolerância ±{tol_default}).")
        else:
            algum_achado = True
            out.append(f"- **{campo}**: DIVERGE — Giovanni cita {valor_citado} {unidade}, pbj-scanner calcula "
                       f"{valor_csv:.4g} {unidade} em {linha['data']} ({detalhe}, acima da tolerância ±{tol_default}). "
                       f"Possíveis causas: fonte on-chain diferente (Giovanni pode não usar bitcoin-data.com/"
                       f"bgeometrics), definição de LTH/STH com corte de dias diferente, ou atraso de atualização "
                       f"de uma das duas fontes — checar antes de registrar como erro factual.")
    out.append("")
    if algum_achado:
        out.append("**Veredito**: pelo menos um indicador de fundo citado diverge do recalculo independente "
                    "acima da tolerância — candidato a achado de severidade média/alta na auditoria desta edição.")
    else:
        out.append("**Veredito**: indicadores de fundo citados conferem com o recalculo independente "
                    "(pbj-scanner) dentro da tolerância — sem achado nesta checagem.")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default=CSV, help=f"caminho do btc_indicadores.csv (default: {CSV})")
    ap.add_argument("--data", help="data citada pelo Giovanni, AAAA-MM-DD")
    ap.add_argument("--janela-dias", type=int, default=3, help="janela de tolerância de data se a data exata faltar no CSV (default: 3)")
    ap.add_argument("--dias-abaixo", type=float, help="dias_abaixo_custo_lth citado na edição")
    ap.add_argument("--lth-sth-ratio", type=float, help="lth_sth_ratio citado na edição")
    ap.add_argument("--margem-sobre-lth-pct", type=float, help="margem_sobre_lth_pct citada na edição")
    ap.add_argument("--mvrv-zscore", type=float, help="mvrv_zscore citado na edição")
    ap.add_argument("--json", help="caminho de um JSON com {\"data\":..., \"dias_abaixo_custo_lth\":..., ...} em vez dos argumentos acima")
    args = ap.parse_args()

    if args.json:
        with open(args.json) as f:
            payload = json.load(f)
        data_citada = payload.pop("data")
        citados = payload
    else:
        if not args.data:
            ap.error("informe --data (ou --json)")
        data_citada = args.data
        citados = {}
        if args.dias_abaixo is not None: citados["dias_abaixo_custo_lth"] = args.dias_abaixo
        if args.lth_sth_ratio is not None: citados["lth_sth_ratio"] = args.lth_sth_ratio
        if args.margem_sobre_lth_pct is not None: citados["margem_sobre_lth_pct"] = args.margem_sobre_lth_pct
        if args.mvrv_zscore is not None: citados["mvrv_zscore"] = args.mvrv_zscore
        if not citados:
            ap.error("informe ao menos um valor citado (--dias-abaixo, --lth-sth-ratio, --margem-sobre-lth-pct ou --mvrv-zscore)")

    print(checar(data_citada, citados, csv_path=args.csv, janela_dias=args.janela_dias))


if __name__ == "__main__":
    main()
