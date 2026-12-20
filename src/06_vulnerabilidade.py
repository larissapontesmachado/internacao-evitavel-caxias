"""
Análise 4 - Índice de vulnerabilidade por bairro (Censo 2022) e relação com a ICSAP.

Indicadores (% dos domicílios particulares permanentes ocupados, ou das pessoas 15+):
  sem_agua     sem rede geral de distribuição de água       (V00111)
  esgoto_inad  esgoto fora da rede/fossa ligada à rede      (V00309, V00310)
  sem_lixo     lixo não coletado no domicílio               (V00397)
  sem_banheiro sem banheiro nem sanitário                   (V00238)
  analfab      pessoas de 15+ que não sabem ler e escrever  (V00900, V00901)
Índice = 1º componente principal (PCA) dos indicadores padronizados, escala 0-100.
Taxas padronizadas por idade (método direto; padrão = população de Caxias).

Uso: .venv\\Scripts\\python -I src\\06_vulnerabilidade.py   (depois de 05_analises.py)
"""
import json
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
IBGE = RAIZ / "dados_brutos" / "ibge"
JSON = RAIZ / "site" / "dados.json"
MUN = "3301702"
ANOS = 3.0


def ler(nome):
    z = zipfile.ZipFile(IBGE / nome)
    def filtra(c):
        c.columns = [x.upper().strip() for x in c.columns]
        return c[c["CD_BAIRRO"].str.startswith(MUN)]
    df = pd.concat(filtra(c) for c in pd.read_csv(
        z.open(z.namelist()[0]), sep=";", dtype=str, encoding="latin-1", chunksize=100_000))
    return df.set_index("CD_BAIRRO")


partes = [ler(f) for f in ["bairros_basico.zip", "bairro_dom1.zip", "bairro_dom2.zip",
                           "bairro_dom3.zip", "bairro_alfab.zip", "bairro_demog.zip"]]
c = pd.concat([p[[x for x in p.columns if x.startswith("V")]] for p in partes], axis=1)
c = c.loc[:, ~c.columns.duplicated()].apply(lambda s: pd.to_numeric(s.str.replace(",", "."), errors="coerce"))

dom = c["V0007"]
ind = pd.DataFrame({
    "sem_agua": 1 - c["V00111"] / dom,
    "esgoto_inad": 1 - (c["V00309"] + c["V00310"]) / dom,
    "sem_lixo": 1 - c["V00397"] / dom,
    "sem_banheiro": c["V00238"] / dom,
    "analfab": c["V00901"] / (c["V00900"] + c["V00901"]),
}).clip(0, 1)
ind = ind[c["V0001"] >= 50]  # bairros quase sem moradores não entram no índice

z = (ind - ind.mean()) / ind.std(ddof=0)
z = z.fillna(0)
u, s, vt = np.linalg.svd(z.to_numpy(), full_matrices=False)
pc1 = z.to_numpy() @ vt[0]
if np.corrcoef(pc1, ind.mean(axis=1))[0, 1] < 0:   # orienta: maior = mais vulnerável
    pc1, vt0 = -pc1, -vt[0]
else:
    vt0 = vt[0]
var_exp = float(s[0] ** 2 / (s ** 2).sum())
idx = pd.Series(100 * (pc1 - pc1.min()) / (pc1.max() - pc1.min()), index=ind.index, name="indice")
tercil = pd.qcut(idx, 3, labels=["Baixa", "Média", "Alta"])

# --- ICSAP por bairro e faixa etária
p = lambda x: str(x).replace("\\", "/")  # noqa: E731
con = duckdb.connect(str(RAIZ / "dados" / "caxias.duckdb"), read_only=True)
casos = con.execute("""
  SELECT cd_bairro, faixa_etaria, count(*) n FROM fato_internacao
  WHERE icsap AND cd_bairro IS NOT NULL AND mes BETWEEN DATE '2023-01-01' AND DATE '2025-12-01'
  GROUP BY 1,2""").df().pivot(index="cd_bairro", columns="faixa_etaria", values="n").fillna(0)
FX = {"0-4": ["V01031"], "5-14": ["V01032", "V01033"], "15-39": ["V01034", "V01035", "V01036", "V01037"],
      "40-59": ["V01038", "V01039"], "60+": ["V01040", "V01041"]}
pop_fx = pd.DataFrame({f: c[v].sum(axis=1) for f, v in FX.items()})
padrao = pop_fx.sum() / pop_fx.sum().sum()


def taxa_padronizada(cas, pop):
    r = (cas / ANOS) / pop.replace(0, np.nan) * 10000
    return float((r.fillna(0) * padrao).sum())


casos = casos.reindex(index=ind.index, columns=list(FX), fill_value=0)
b = pd.DataFrame({"indice": idx.round(1), "grupo": tercil.astype(str), "n": casos.sum(axis=1)})
b["taxa_pad"] = [taxa_padronizada(casos.loc[i], pop_fx.loc[i]) if b.n[i] >= 10 else np.nan for i in b.index]

grupos = []
for g in ["Baixa", "Média", "Alta"]:
    ids = b.index[b.grupo == g]
    cas, pop = casos.loc[ids].sum(), pop_fx.loc[ids].sum()
    grupos.append({"grupo": g, "bairros": int(len(ids)), "populacao": int(pop.sum()),
                   "casos": int(cas.sum()), "taxa_pad": round(taxa_padronizada(cas, pop), 1)})
a, bb = grupos[2]["casos"], grupos[0]["casos"]
rr = grupos[2]["taxa_pad"] / grupos[0]["taxa_pad"]
ic = np.exp(np.log(rr) + np.array([-1.96, 1.96]) * np.sqrt(1 / a + 1 / bb))
ok = b.dropna(subset=["taxa_pad"])
spearman = float(ok[["indice", "taxa_pad"]].rank().corr().iloc[0, 1])

out = json.loads(JSON.read_text(encoding="utf-8"))
out["vulnerabilidade"] = {
    "grupos": grupos, "razao_alta_baixa": round(rr, 2), "ic95": [round(x, 2) for x in ic],
    "spearman": round(spearman, 2), "bairros_no_teste": int(len(ok)),
    "variancia_explicada_pc1": round(var_exp, 2),
    "pesos": {k: round(float(w), 2) for k, w in zip(ind.columns, vt0)},
}
for x in out["bairros"]:
    i = x["cd_bairro"]
    if i in b.index:
        x["indice"] = float(b.indice[i]); x["grupo"] = b.grupo[i]
        x["taxa_pad"] = None if pd.isna(b.taxa_pad[i]) else round(float(b.taxa_pad[i]), 1)
        x["indicadores"] = {k: round(100 * float(v), 1) for k, v in ind.loc[i].items()}
JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out["vulnerabilidade"], ensure_ascii=False, indent=1))
print(b.sort_values("indice", ascending=False).head(8).join(ind.round(3)).to_string())
