"""
Análise 5 - Quem morre de doença evitável.
Regressão logística do óbito hospitalar nas internações ICSAP de moradores de Caxias.

  óbito ~ faixa etária + sexo + grupo de doença + urgência + internado fora de Caxias
          + distrito de residência
Treino: 2023-2025. Teste: jan-out/2026 (meses não vistos pelo modelo), avaliado por AUC.
Implementação em NumPy (IRLS / Newton-Raphson), com erros-padrão pela matriz de informação.
Acrescenta a seção "obitos" ao site/dados.json.

Uso: .venv\\Scripts\\python -I src\\08_obitos.py
"""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
JSON = RAIZ / "site" / "dados.json"
con = duckdb.connect(str(RAIZ / "dados" / "caxias.duckdb"), read_only=True)
df = con.execute("""
  SELECT f.obito::INT obito, f.idade, f.sexo, f.icsap_bloco bloco, f.carater,
         NOT f.internado_em_caxias fora, year(f.mes) ano, b.distrito_num, f.dias, f.valor
  FROM fato_internacao f LEFT JOIN dim_bairro b USING (cd_bairro)
  WHERE f.icsap
""").df()

df["faixa"] = pd.cut(df.idade, [-1, 14, 39, 59, 79, 200], labels=["0-14", "15-39", "40-59", "60-79", "80+"]).astype(str)
df["masc"] = (df.sexo == "1").astype(int)
df["urgencia"] = (df.carater != "01").astype(int)
df["distrito"] = df.distrito_num.map({1: "1º Duque de Caxias", 2: "2º Campos Elyseos",
                                      3: "3º Imbariê", 4: "4º Xerém"}).fillna("Bairro desconhecido")
df["fora"] = df.fora.astype(int)

REF = {"faixa": "40-59", "bloco": "Cardiovasculares e crônicas", "distrito": "1º Duque de Caxias"}
cols = []
X = pd.DataFrame({"intercepto": 1.0}, index=df.index)
for var, ref in REF.items():
    for nivel in sorted(df[var].unique()):
        if nivel != ref:
            X[f"{var}={nivel}"] = (df[var] == nivel).astype(float)
for v in ["masc", "urgencia", "fora"]:
    X[v] = df[v].astype(float)
y = df.obito.to_numpy(float)


def logit(Xm, ym, it=50):
    b = np.zeros(Xm.shape[1])
    for _ in range(it):
        p = 1 / (1 + np.exp(-Xm @ b))
        W = p * (1 - p)
        H = Xm.T @ (Xm * W[:, None])
        passo = np.linalg.solve(H, Xm.T @ (ym - p))
        b += passo
        if np.abs(passo).max() < 1e-8:
            break
    p = 1 / (1 + np.exp(-Xm @ b))
    H = Xm.T @ (Xm * (p * (1 - p))[:, None])
    return b, np.sqrt(np.diag(np.linalg.inv(H)))


def auc(score, alvo):
    ordem = pd.Series(score).rank().to_numpy()
    n1 = alvo.sum(); n0 = len(alvo) - n1
    return float((ordem[alvo == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


treino = (df.ano <= 2025).to_numpy()
b, se = logit(X[treino].to_numpy(), y[treino])
p_teste = 1 / (1 + np.exp(-X[~treino].to_numpy() @ b))
auc_teste = auc(p_teste, y[~treino])
auc_treino = auc(1 / (1 + np.exp(-X[treino].to_numpy() @ b)), y[treino])
# calibração no teste: óbitos previstos x observados
calib = {"previstos": round(float(p_teste.sum())), "observados": int(y[~treino].sum())}

# modelo final em todos os dados, para as razões de chance
b, se = logit(X.to_numpy(), y)
tab = pd.DataFrame({"variavel": X.columns, "or": np.exp(b), "ic_inf": np.exp(b - 1.96 * se),
                    "ic_sup": np.exp(b + 1.96 * se)}).iloc[1:]
tab = tab.round(2)

desc = lambda col: (df.groupby(col).agg(internacoes=("obito", "size"), obitos=("obito", "sum"))  # noqa: E731
                    .assign(letalidade=lambda t: (100 * t.obitos / t.internacoes).round(1))
                    .reset_index().rename(columns={col: "grupo"}))
fx = desc("faixa"); fx = fx.set_index("grupo").loc[["0-14", "15-39", "40-59", "60-79", "80+"]].reset_index()
rec = lambda t: json.loads(t.to_json(orient="records", force_ascii=False))  # noqa: E731

out = json.loads(JSON.read_text(encoding="utf-8"))
out["obitos"] = {
    "internacoes": int(len(df)), "obitos": int(df.obito.sum()),
    "letalidade": round(100 * df.obito.mean(), 1),
    "obitos_ano": round(float(df[df.ano <= 2025].obito.sum()) / 3),
    "por_faixa": rec(fx), "por_bloco": rec(desc("bloco").sort_values("letalidade", ascending=False)),
    "por_local": rec(desc("fora")), "por_sexo": rec(desc("masc")),
    "modelo": {"auc_teste": round(auc_teste, 3), "auc_treino": round(auc_treino, 3),
               "n_treino": int(treino.sum()), "n_teste": int((~treino).sum()), "calibracao": calib,
               "razoes_chance": rec(tab)},
}
JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
o = out["obitos"]
print(f"ICSAP: {o['internacoes']:,}  óbitos: {o['obitos']:,}  letalidade: {o['letalidade']}%  óbitos/ano: {o['obitos_ano']}")
print(f"AUC treino {auc_treino:.3f} | teste 2026 {auc_teste:.3f} | calibração {calib}")
print(tab.to_string(index=False))
print(fx.to_string(index=False))
print(pd.DataFrame(o["por_bloco"]).to_string(index=False))
print(pd.DataFrame(o["por_local"]).to_string(index=False))
