"""
Localiza os estabelecimentos de Caxias que internaram moradores: nome e coordenadas
pela API de dados abertos do CNES; bairro pelo endereço do CNEFE mais próximo.
(CEP de rodovia atravessa vários bairros, por isso não serve para localizar hospital.)

Uso: .venv\\Scripts\\python -I src\\03b_hospitais.py
"""
import json
import time
import urllib.request
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
REF = RAIZ / "dados" / "referencia"
API = "https://apidadosabertos.saude.gov.br/cnes/estabelecimentos/{}"

p = lambda x: str(x).replace("\\", "/")  # noqa: E731
cnes = duckdb.sql(f"""SELECT DISTINCT CNES FROM read_parquet('{p(RAIZ / 'dados' / 'sih')}/rd_*.parquet')
                       WHERE MUNIC_MOV = '330170'""").df().CNES.tolist()

linhas = []
for c in cnes:
    try:
        d = json.load(urllib.request.urlopen(API.format(int(c)), timeout=30))
        linhas.append((c, d.get("nome_fantasia"), d.get("latitude_estabelecimento_decimo_grau"),
                       d.get("longitude_estabelecimento_decimo_grau")))
    except Exception as e:
        print("falha", c, e)
        linhas.append((c, None, None, None))
    time.sleep(0.3)
h = pd.DataFrame(linhas, columns=["cnes", "nome", "lat", "lon"])

z = zipfile.ZipFile(RAIZ / "dados_brutos" / "cnefe" / "cnefe_caxias.zip")
cn = pd.read_csv(z.open(z.namelist()[0]), sep=";", dtype=str, usecols=["COD_SETOR", "LATITUDE", "LONGITUDE"])
cn = cn.dropna()
xy = cn[["LATITUDE", "LONGITUDE"]].astype(float).to_numpy()
setores = pd.read_csv(REF / "setor_bairro.csv", dtype=str).set_index("setor")["cd_bairro"]

def bairro(lat, lon):
    if pd.isna(lat):
        return None
    i = int(np.argmin(((xy - [lat, lon]) ** 2).sum(axis=1)))
    return setores.get(cn["COD_SETOR"].iloc[i].rstrip("P").replace("P", ""))

h["cd_bairro"] = [bairro(a, b) for a, b in zip(h.lat, h.lon)]
h.to_csv(REF / "hospitais.csv", index=False)
print(f"{len(h)} estabelecimentos; com bairro: {h.cd_bairro.notna().sum()}")
