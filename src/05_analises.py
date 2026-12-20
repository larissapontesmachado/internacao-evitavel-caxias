"""
Análises a partir do banco DuckDB. Gera site/dados.json (só agregados).

 1. Qualidade de dados   - status do CEP, CEPs de hospital, completude mensal
 2. Onde a APS falha     - taxa ICSAP por 10 mil hab./ano, por distrito e bairro
 3. Custo e evasão       - R$ pagos, % internados fora do distrito e de Caxias
Período das taxas: 2023-01 a 2025-12 (36 meses completos).
Privacidade: grupos com menos de 10 internações são suprimidos.

Uso: .venv\\Scripts\\python -I src\\05_analises.py
"""
import json
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
DB = RAIZ / "dados" / "caxias.duckdb"
SAIDA = RAIZ / "site" / "dados.json"
ANOS = 3.0  # 2023-2025
MIN_CASOS = 10

con = duckdb.connect(str(DB), read_only=True)
q = lambda sql: con.execute(sql).df()  # noqa: E731
rec = lambda df: json.loads(df.to_json(orient="records", force_ascii=False))  # noqa: E731
PER = "mes BETWEEN DATE '2023-01-01' AND DATE '2025-12-01'"

out = {}

# ---------------------------------------------------------------- 1. qualidade
out["qualidade"] = {
    "total": int(q("SELECT count(*) n FROM fato_internacao").n[0]),
    "status": rec(q("""SELECT cep_status, count(*) n, round(100.0*count(*)/sum(count(*)) OVER (),1) pct
                      FROM fato_internacao GROUP BY 1 ORDER BY n DESC""")),
    "ceps_hospital": rec(q("""
        SELECT cep, count(*) n, round(100.0*max(c)/count(*),0) pct_um_hospital FROM (
          SELECT cep, count(*) OVER (PARTITION BY cep, cnes) c FROM fato_internacao
        ) GROUP BY cep ORDER BY n DESC LIMIT 5""")),
    "mediana_por_cep": float(q("""SELECT median(n) m FROM (SELECT cep, count(*) n FROM fato_internacao
                                  WHERE cep_status='ok' GROUP BY cep)""").m[0]),
    "mensal": rec(q("""SELECT strftime(mes,'%Y-%m') mes, count(*) n, sum(icsap::INT) icsap
                      FROM fato_internacao GROUP BY mes ORDER BY mes""")),
}

# ------------------------------------------------- 2. taxas por distrito e bairro
base = f"""
  FROM fato_internacao f JOIN dim_bairro b USING (cd_bairro)
  WHERE f.icsap AND {PER}
"""
dist = q(f"""
  WITH c AS (SELECT b.distrito_num, b.distrito, count(*) n, sum(valor) valor,
                    sum(obito::INT) obitos,
                    avg((NOT internado_em_caxias)::INT) fora_caxias
             {base} GROUP BY 1,2),
       p AS (SELECT distrito_num, sum(populacao) pop FROM dim_bairro GROUP BY 1)
  SELECT c.*, p.pop, round(n/{ANOS}/p.pop*10000,1) taxa
  FROM c JOIN p USING (distrito_num) ORDER BY distrito_num""")
bai = q(f"""
  WITH c AS (SELECT cd_bairro, count(*) n {base} GROUP BY 1)
  SELECT b.cd_bairro, b.bairro, b.distrito_num, b.populacao, coalesce(c.n,0) n,
         CASE WHEN coalesce(c.n,0) >= {MIN_CASOS} THEN round(c.n/{ANOS}/b.populacao*10000,1) END taxa
  FROM dim_bairro b LEFT JOIN c USING (cd_bairro) ORDER BY distrito_num, taxa DESC NULLS LAST""")
bai.loc[bai.n < MIN_CASOS, "n"] = None
out["distritos"] = rec(dist)
out["bairros"] = rec(bai)

# taxa do município inteiro, incluindo internações sem bairro (para comparar a cobertura)
mun = q(f"""SELECT count(*) n, sum(valor) valor FROM fato_internacao WHERE icsap AND {PER}""")
pop = int(q("SELECT sum(populacao) p FROM dim_bairro").p[0])
out["municipio"] = {
    "icsap_ano": round(float(mun.n[0]) / ANOS), "valor_ano": round(float(mun.valor[0]) / ANOS),
    "taxa": round(float(mun.n[0]) / ANOS / pop * 10000, 1), "populacao": pop,
    "pct_localizado": round(100 * float(dist.n.sum()) / float(mun.n[0]), 1),
    "pct_icsap": float(q(f"SELECT round(100*avg(icsap::INT),1) p FROM fato_internacao WHERE {PER}").p[0]),
    "fora_caxias_todas": float(q(f"SELECT round(100*avg((NOT internado_em_caxias)::INT),1) p FROM fato_internacao WHERE {PER}").p[0]),
}

# -------------------------------------------- 3. doenças, idade e evasão por distrito
out["grupos"] = rec(q(f"""
  SELECT b.distrito_num, i.grupo_nome grupo, count(*) n
  FROM fato_internacao f JOIN dim_bairro b USING (cd_bairro)
  JOIN (SELECT DISTINCT grupo, grupo_nome FROM dim_icsap) i ON i.grupo = f.icsap_grupo
  WHERE f.icsap AND {PER} GROUP BY 1,2 HAVING count(*) >= {MIN_CASOS} ORDER BY 1, n DESC"""))
out["faixas"] = rec(q(f"""
  SELECT faixa_etaria, count(*) n FROM fato_internacao WHERE icsap AND {PER}
  GROUP BY 1 ORDER BY min(idade)"""))
out["evasao"] = rec(q(f"""
  SELECT b.distrito_num,
         round(100*avg((NOT internado_em_caxias)::INT),1) fora_caxias,
         round(100*avg(CASE WHEN NOT internado_em_caxias THEN 1
                            WHEN bh.distrito_num IS NULL THEN NULL
                            WHEN bh.distrito_num <> b.distrito_num THEN 1 ELSE 0 END),1) fora_distrito
  FROM fato_internacao f JOIN dim_bairro b USING (cd_bairro)
  LEFT JOIN dim_bairro bh ON bh.cd_bairro = f.cd_bairro_hospital
  WHERE f.icsap AND {PER} GROUP BY 1 ORDER BY 1"""))
out["destinos"] = rec(q(f"""
  SELECT CASE WHEN internado_em_caxias THEN 'Duque de Caxias'
              WHEN munic_mov='330455' THEN 'Rio de Janeiro' ELSE 'Outros municípios' END destino,
         count(*) n
  FROM fato_internacao WHERE icsap AND {PER} GROUP BY 1 ORDER BY n DESC"""))

SAIDA.parent.mkdir(parents=True, exist_ok=True)
SAIDA.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: out[k] for k in ("municipio", "distritos", "evasao", "destinos")}, ensure_ascii=False, indent=1))
print("status CEP:", out["qualidade"]["status"])
print("CEPs hospital:", out["qualidade"]["ceps_hospital"])
print(f"JSON: {SAIDA.stat().st_size/1024:.0f} KB")
