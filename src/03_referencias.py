"""
Tabelas de referência (dimensões):
- icsap.csv: CID-10 -> grupo ICSAP (Portaria SAS/MS nº 221/2008) e bloco de doença
- bairros.csv: 41 bairros oficiais de Caxias (IBGE, Censo 2022), distrito e população
- cep_bairro.csv: CEP -> bairro, pelo CNEFE 2022 (endereços do Censo com setor censitário)

Uso: .venv\\Scripts\\python -I src\\03_referencias.py
"""
import re
import zipfile
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
IBGE = RAIZ / "dados_brutos" / "ibge"
REF = RAIZ / "dados" / "referencia"
MUN = "3301702"

# --------------------------------------------------------------- ICSAP
# Anexo da Portaria SAS/MS nº 221/2008 (texto em bvsms.saude.gov.br).
ICSAP = {
    1: ("Preveníveis por imunização e condições sensíveis",
        "A37 A36 A33-A35 B26 B06 B05 A95 B16 G00.0 A17.0 A19 A15.0-A15.9 A16.0-A16.9 "
        "A17.1-A17.9 A18 I00-I02 A51-A53 B50-B54 B77"),
    2: ("Gastroenterites infecciosas e complicações", "E86 A00-A09"),
    3: ("Anemia", "D50"),
    4: ("Deficiências nutricionais", "E40-E46 E50-E64"),
    5: ("Infecções de ouvido, nariz e garganta", "H66 J00 J01 J02 J03 J06 J31"),
    6: ("Pneumonias bacterianas", "J13 J14 J15.3 J15.4 J15.8 J15.9 J18.1"),
    7: ("Asma", "J45 J46"),
    8: ("Doenças pulmonares", "J20 J21 J40 J41 J42 J43 J47 J44"),
    9: ("Hipertensão", "I10 I11"),
    10: ("Angina", "I20"),
    11: ("Insuficiência cardíaca", "I50 J81"),
    12: ("Doenças cerebrovasculares", "I63-I67 I69 G45-G46"),
    13: ("Diabetes mellitus",
         "E10.0-E10.9 E11.0-E11.9 E12.0-E12.9 E13.0-E13.9 E14.0-E14.9"),
    14: ("Epilepsias", "G40 G41"),
    15: ("Infecção no rim e trato urinário", "N10 N11 N12 N30 N34 N39.0"),
    16: ("Infecção da pele e tecido subcutâneo", "A46 L01 L02 L03 L04 L08"),
    17: ("Doença inflamatória de órgãos pélvicos femininos", "N70 N71 N72 N73 N75 N76"),
    18: ("Úlcera gastrointestinal", "K25-K28 K92.0 K92.1 K92.2"),
    19: ("Doenças relacionadas ao pré-natal e parto", "O23 A50 P35.0"),
}
BLOCO = {**{g: "Respiratórias" for g in (5, 6, 7, 8)},
         **{g: "Cardiovasculares e crônicas" for g in (9, 10, 11, 12, 13)},
         **{g: "Infecciosas" for g in (2, 15, 16)},
         **{g: "Materno-infantis" for g in (19,)},
         **{g: "Outras" for g in (1, 3, 4, 14, 17, 18)}}


def expandir(token: str) -> list[str]:
    """'A15.0-A15.9' -> ['A150',...,'A159'];  'I63-I67' -> ['I63',...,'I67'];  'J45' -> ['J45']."""
    t = token.replace(".", "")
    if "-" not in t:
        return [t]
    a, b = t.split("-")
    letra = a[0]
    assert b[0] == letra and len(a) == len(b), token
    return [f"{letra}{n:0{len(a) - 1}d}" for n in range(int(a[1:]), int(b[1:]) + 1)]


def tabela_icsap() -> pd.DataFrame:
    linhas = []
    for g, (nome, cods) in ICSAP.items():
        for tok in cods.split():
            for c in expandir(tok):
                linhas.append((c, g, nome, BLOCO[g]))
    df = pd.DataFrame(linhas, columns=["cid_prefixo", "grupo", "grupo_nome", "bloco"])
    assert not df["cid_prefixo"].duplicated().any()
    return df


def ler_zip(nome: str, filtro_col: str = "CD_MUN") -> pd.DataFrame:
    z = zipfile.ZipFile(IBGE / nome)
    partes = pd.read_csv(z.open(z.namelist()[0]), sep=";", dtype=str,
                         encoding="latin-1", chunksize=200_000)
    return pd.concat(p[p[filtro_col] == MUN] for p in partes)


if __name__ == "__main__":
    REF.mkdir(parents=True, exist_ok=True)

    ic = tabela_icsap()
    ic.to_csv(REF / "icsap.csv", index=False)
    print(f"ICSAP: {len(ic)} prefixos de CID em {ic.grupo.nunique()} grupos")

    b = ler_zip("bairros_basico.zip")
    bairros = pd.DataFrame({
        "cd_bairro": b["CD_BAIRRO"], "bairro": b["NM_BAIRRO"],
        "distrito": b["NM_DIST"], "populacao": pd.to_numeric(b["v0001"]),
        "area_km2": pd.to_numeric(b["AREA_KM2"].str.replace(",", "."), errors="coerce")})
    ordem = {"Duque de Caxias": 1, "Campos Elyseos": 2, "Imbariê": 3, "Xerém": 4}
    bairros["distrito_num"] = bairros["distrito"].map(ordem)
    assert bairros["distrito_num"].notna().all(), bairros["distrito"].unique()
    bairros.to_csv(REF / "bairros.csv", index=False)
    print(f"Bairros: {len(bairros)}, população {bairros.populacao.sum():,}")

    s = ler_zip("setor_basico.zip")
    setor_bairro = dict(zip(s["CD_SETOR"], s["CD_BAIRRO"]))
    pd.DataFrame({"setor": s["CD_SETOR"], "cd_bairro": s["CD_BAIRRO"]}).to_csv(REF / "setor_bairro.csv", index=False)

    z = zipfile.ZipFile(RAIZ / "dados_brutos" / "cnefe" / "cnefe_caxias.zip")
    cn = pd.read_csv(z.open(z.namelist()[0]), sep=";", dtype=str,
                     usecols=["CEP", "COD_SETOR", "COD_ESPECIE"])
    cn["setor"] = cn["COD_SETOR"].str.replace(r"\D", "", regex=True)
    cn["cd_bairro"] = cn["setor"].map(setor_bairro)
    print(f"CNEFE: {len(cn):,} endereços; setor sem bairro: {cn.cd_bairro.isna().mean():.2%}")
    # domicílios particulares (espécie 1) representam onde as pessoas moram
    dom = cn[cn["COD_ESPECIE"] == "1"].dropna(subset=["cd_bairro"])
    cont = dom.groupby(["CEP", "cd_bairro"]).size().rename("n").reset_index()
    tot = cont.groupby("CEP")["n"].transform("sum")
    cont["share"] = cont["n"] / tot
    top = cont.sort_values(["CEP", "n"], ascending=[True, False]).drop_duplicates("CEP")
    top = top.rename(columns={"CEP": "cep", "n": "enderecos_bairro"})
    top["enderecos_cep"] = top["enderecos_bairro"] / top["share"]
    top[["cep", "cd_bairro", "share", "enderecos_cep"]].to_csv(REF / "cep_bairro.csv", index=False)
    print(f"CEPs mapeados: {len(top):,}; com bairro único (share=1): {(top.share == 1).mean():.1%}")
