"""
Passo 0 - Validar se o projeto no nível de bairro é viável.
Pergunta: as internações do SIH-SUS de moradores de Duque de Caxias
trazem CEP de residência preenchido e utilizável?

Uso (na pasta hackathon-sus):  .venv\\Scripts\\python -I src\\01_validar_cep_caxias.py
Não usa PySUS: o leitor de .dbc está em src/datasus_io.py (Python puro).
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
import datasus_io as dio  # noqa: E402
import pandas as pd       # noqa: E402

UF = "RJ"
ANO = 2024
MESES = [1, 2, 3]            # 3 meses só para validar; depois amplia
MUN_CAXIAS = "330170"        # código IBGE de 6 dígitos usado no SIH
BRUTOS = RAIZ / "dados_brutos" / "sih"
SAIDA = RAIZ / "dados" / "sih_caxias_amostra.parquet"

COLS = ["MUNIC_RES", "MUNIC_MOV", "CEP", "DIAG_PRINC", "VAL_TOT", "DT_INTER",
        "IDADE", "COD_IDADE", "SEXO", "DIAS_PERM", "MORTE", "CNES"]

frames = []
for mes in MESES:
    arq = dio.baixar_sih("RD", UF, ANO, mes, BRUTOS)
    print(f"Lendo {arq.name}...")
    d = dio.ler_dbc(arq, COLS)
    faltando = [c for c in COLS if c not in d.columns]
    if faltando:
        print("  Aviso - colunas ausentes:", faltando)
    frames.append(d)
df = pd.concat(frames, ignore_index=True)

cx = df[df["MUNIC_RES"].str[:6] == MUN_CAXIAS].copy()
cx["CEP"] = cx["CEP"].str.strip().str.zfill(8)
formato_ok = cx["CEP"].str.match(r"^\d{8}$")
faixa_caxias = cx["CEP"].str.match(r"^25[0-2]\d{5}$")          # 25000-000 a 25299-999
generico = cx["CEP"].str.endswith("000")                        # CEP de cidade/distrito, sem logradouro
cep_util = faixa_caxias & ~generico

print(f"\nInternações no RJ ({len(MESES)} meses): {len(df):,}")
print(f"Internações de moradores de Caxias: {len(cx):,}")
print(f"CEP com 8 dígitos: {formato_ok.mean():.1%}")
print(f"CEP na faixa de Caxias (250xx-252xx): {faixa_caxias.mean():.1%}")
print(f"CEP genérico (termina em 000): {generico.mean():.1%}")
print(f"CEP UTILIZÁVEL p/ bairro (faixa ok e não genérico): {cep_util.mean():.1%}")
print(f"CEPs distintos utilizáveis: {cx.loc[cep_util, 'CEP'].nunique():,}")
print(f"Internados FORA de Caxias: {(cx['MUNIC_MOV'].str[:6] != MUN_CAXIAS).mean():.1%}")

print("\nPrefixo (3 dígitos) dos CEPs de moradores de Caxias:")
print(cx["CEP"].str[:3].value_counts().head(8).to_string())

print("\nTop 10 municípios de internação dos moradores de Caxias:")
print(cx["MUNIC_MOV"].value_counts().head(10).to_string())

print("\nTop 15 CEPs por nº de internações:")
print(cx.loc[faixa_caxias, "CEP"].value_counts().head(15).to_string())

print("\nPreenchimento dos campos para a análise de perfil:")
for c in ["DIAG_PRINC", "IDADE", "SEXO", "DIAS_PERM", "MORTE", "CNES", "VAL_TOT"]:
    if c in cx.columns:
        vazio = cx[c].isna() | (cx[c].str.strip() == "")
        print(f"  {c}: {1 - vazio.mean():.1%} preenchido")

SAIDA.parent.mkdir(parents=True, exist_ok=True)
cx.to_parquet(SAIDA, index=False)
print(f"\nAmostra salva em {SAIDA}")
