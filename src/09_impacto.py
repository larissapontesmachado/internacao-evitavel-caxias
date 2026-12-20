"""
Análise 6 - Impacto financeiro e humano das internações evitáveis (média anual 2023-2025).
Valor = VAL_TOT do SIH (tabela SUS); não inclui complementos municipais, transporte
nem renda perdida. Acrescenta a seção "impacto" ao site/dados.json.

Uso: .venv\\Scripts\\python -I src\\09_impacto.py
"""
import json
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
JSON = RAIZ / "site" / "dados.json"
con = duckdb.connect(str(RAIZ / "dados" / "caxias.duckdb"), read_only=True)
r = con.execute("""
  SELECT count(*)/3 intern_ano, sum(valor)/3 valor_ano, avg(valor) custo_medio,
         sum(dias)/3 dias_ano, avg(dias) dias_medio, sum(dias)/3/365 leitos,
         count(*) FILTER (WHERE idade BETWEEN 15 AND 59)/3 adultos_ano,
         sum(dias) FILTER (WHERE idade BETWEEN 15 AND 59)/3 dias_adultos_ano,
         count(*) FILTER (WHERE idade < 15)/3 criancas_ano,
         count(*) FILTER (WHERE idade >= 60)/3 idosos_ano,
         count(*) FILTER (WHERE obito)/3 obitos_ano,
         count(*) FILTER (WHERE obito AND idade < 60)/3 obitos_menos60_ano,
         sum(valor) FILTER (WHERE NOT internado_em_caxias)/3 valor_fora_ano,
         avg((NOT internado_em_caxias)::INT) pct_fora
  FROM fato_internacao WHERE icsap AND mes BETWEEN DATE '2023-01-01' AND DATE '2025-12-01'
""").df().iloc[0]
out = json.loads(JSON.read_text(encoding="utf-8"))
a = {x["ano"]: x for x in out["tendencia"]["anual"]}
menos_sem = a[2023]["icsap"] - a[2026]["icsap"]          # jan-jun
out["impacto"] = {k: round(float(v), 3 if k == "pct_fora" else 1) for k, v in r.items()}
out["impacto"]["menos_internacoes_ano"] = int(menos_sem * 2)
out["impacto"]["menos_dias_ano"] = round(menos_sem * 2 * float(r.dias_medio))
JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(out["impacto"])
