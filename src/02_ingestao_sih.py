"""
Ingestão do SIH-SUS (AIH reduzida, RD) do RJ, jan/2023 a out/2026.
Mantém só internações de moradores de Duque de Caxias e salva um parquet por mês.
Também registra o total de linhas do estado por arquivo (para a seção de bastidores).

Uso: .venv\\Scripts\\python -I src\\02_ingestao_sih.py
"""
import csv
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
import datasus_io as dio  # noqa: E402

MUN_CAXIAS = "330170"
BRUTOS = RAIZ / "dados_brutos" / "sih"
SAIDA = RAIZ / "dados" / "sih"
COLS = ["N_AIH", "IDENT", "ANO_CMPT", "MES_CMPT", "MUNIC_RES", "MUNIC_MOV", "CEP",
        "DIAG_PRINC", "VAL_TOT", "DT_INTER", "DT_SAIDA", "IDADE", "COD_IDADE", "SEXO",
        "DIAS_PERM", "MORTE", "CNES", "CAR_INT", "PROC_REA"]

PERIODO = [(a, m) for a in range(2023, 2027) for m in range(1, 13) if (a, m) <= (2026, 10)]


def processar(ano_mes):
    ano, mes = ano_mes
    alvo = SAIDA / f"rd_{ano}{mes:02d}.parquet"
    t = time.time()
    arq = dio.baixar_sih("RD", "RJ", ano, mes, BRUTOS)
    df = dio.ler_dbc(arq, COLS)
    total = len(df)
    cx = df[df["MUNIC_RES"].str[:6] == MUN_CAXIAS]
    cx.to_parquet(alvo, index=False)
    return ano, mes, total, len(cx), round(time.time() - t, 1)


if __name__ == "__main__":
    SAIDA.mkdir(parents=True, exist_ok=True)
    log = RAIZ / "dados" / "ingestao_log.csv"
    linhas = []
    with ProcessPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(processar, p): p for p in PERIODO}
        for f in as_completed(futs):
            try:
                r = f.result()
                linhas.append(r)
                print(f"{r[0]}-{r[1]:02d}: RJ={r[2]:,} Caxias={r[3]:,} ({r[4]}s)", flush=True)
            except Exception as e:
                print(f"ERRO {futs[f]}: {e}", flush=True)
    linhas.sort()
    with open(log, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ano", "mes", "linhas_rj", "linhas_caxias", "segundos"])
        w.writerows(linhas)
    print(f"Concluído: {len(linhas)}/{len(PERIODO)} arquivos")
