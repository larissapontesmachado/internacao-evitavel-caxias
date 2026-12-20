"""
Monta o banco analítico (DuckDB) em modelo estrela.

  fato_internacao  - uma linha por AIH de morador de Caxias (jan/2023 a out/2026)
  dim_bairro       - 41 bairros oficiais (IBGE), distrito e população
  dim_cep          - CEP -> bairro (CNEFE 2022)
  dim_icsap        - CID-10 -> grupo ICSAP (Portaria 221/2008)
  dim_hospital     - estabelecimentos do CNES (município e CEP)

Regras de qualidade aplicadas na carga (coluna cep_status):
  ok             CEP do paciente localizado num bairro de Caxias
  cep_hospital   CEP igual ao do hospital que internou, ou CEP com >= 50 internações
                 e >= 80% delas vindas de um único hospital
  generico       CEP terminado em 000 (CEP de cidade, sem logradouro)
  nao_localizado CEP fora do CNEFE de Caxias
  ambiguo        CEP cujo bairro mais comum tem menos de 50% dos domicílios (ex.: rodovias)

Uso: .venv\\Scripts\\python -I src\\04_banco.py
"""
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
REF = DADOS / "referencia"
DB = DADOS / "caxias.duckdb"

if DB.exists():
    DB.unlink()
con = duckdb.connect(str(DB))
p = lambda x: str(x).replace("\\", "/")  # noqa: E731

con.execute(f"CREATE TABLE dim_bairro AS SELECT * FROM read_csv_auto('{p(REF / 'bairros.csv')}', all_varchar=false, types={{'cd_bairro':'VARCHAR'}})")
con.execute(f"CREATE TABLE dim_cep AS SELECT * FROM read_csv_auto('{p(REF / 'cep_bairro.csv')}', types={{'cep':'VARCHAR','cd_bairro':'VARCHAR'}})")
con.execute(f"CREATE TABLE dim_icsap AS SELECT * FROM read_csv_auto('{p(REF / 'icsap.csv')}')")
con.execute(f"CREATE TABLE dim_hospital_local AS SELECT * FROM read_csv_auto('{p(REF / 'hospitais.csv')}', types={{'cnes':'VARCHAR','cd_bairro':'VARCHAR'}})")
con.execute(f"""
CREATE TABLE dim_hospital AS
SELECT CNES AS cnes, substr(CODUFMUN,1,6) AS munic, COD_CEP AS cep, TP_UNID AS tipo_unidade
FROM read_parquet('{p(DADOS / 'cnes_rj.parquet')}')
""")

# --- staging: AIHs normais (IDENT=1), sem duplicatas, no período
con.execute(f"""
CREATE TEMP TABLE stg AS
WITH raw AS (
  SELECT *, row_number() OVER (PARTITION BY N_AIH ORDER BY ANO_CMPT, MES_CMPT) AS rn
  FROM read_parquet('{p(DADOS / 'sih')}/rd_*.parquet')
  WHERE IDENT = '1'
)
SELECT
  N_AIH AS n_aih,
  strptime(DT_INTER, '%Y%m%d')::DATE AS dt_inter,
  lpad(trim(CEP), 8, '0') AS cep,
  upper(trim(DIAG_PRINC)) AS cid,
  CASE COD_IDADE WHEN '4' THEN IDADE::INT WHEN '5' THEN 100 + IDADE::INT ELSE 0 END AS idade,
  SEXO AS sexo,
  DIAS_PERM::INT AS dias,
  MORTE = '1' AS obito,
  VAL_TOT::DOUBLE AS valor,
  CNES AS cnes,
  MUNIC_MOV AS munic_mov,
  CAR_INT AS carater
FROM raw WHERE rn = 1
""")
con.execute("DELETE FROM stg WHERE dt_inter < DATE '2023-01-01' OR dt_inter > DATE '2026-10-31'")

# --- regra do CEP de hospital (por concentração)
con.execute("""
CREATE TEMP TABLE cep_conc AS
SELECT cep, count(*) AS n, max(c) / count(*) AS top_share FROM (
  SELECT cep, cnes, count(*) OVER (PARTITION BY cep, cnes) AS c FROM stg
) GROUP BY cep
""")

con.execute("""
CREATE TABLE fato_internacao AS
SELECT
  s.*,
  date_trunc('month', s.dt_inter)::DATE AS mes,
  i.grupo AS icsap_grupo,
  i.bloco AS icsap_bloco,
  i.grupo IS NOT NULL AS icsap,
  CASE
    WHEN s.cep = h.cep OR (cc.n >= 50 AND cc.top_share >= 0.8) THEN 'cep_hospital'
    WHEN s.cep LIKE '%000' THEN 'generico'
    WHEN c.cd_bairro IS NULL THEN 'nao_localizado'
    WHEN c.share < 0.5 THEN 'ambiguo'
    ELSE 'ok' END AS cep_status,
  CASE WHEN s.cep = h.cep OR (cc.n >= 50 AND cc.top_share >= 0.8) OR s.cep LIKE '%000' OR c.share < 0.5
       THEN NULL ELSE c.cd_bairro END AS cd_bairro,
  s.munic_mov = '330170' AS internado_em_caxias,
  hc.cd_bairro AS cd_bairro_hospital,
  CASE WHEN s.idade < 5 THEN '0-4' WHEN s.idade < 15 THEN '5-14' WHEN s.idade < 40 THEN '15-39'
       WHEN s.idade < 60 THEN '40-59' ELSE '60+' END AS faixa_etaria
FROM stg s
LEFT JOIN dim_icsap i
  ON i.cid_prefixo = substr(s.cid, 1, 4) OR (length(i.cid_prefixo) = 3 AND i.cid_prefixo = substr(s.cid, 1, 3))
LEFT JOIN dim_hospital h ON h.cnes = s.cnes
LEFT JOIN dim_hospital_local hc ON hc.cnes = s.cnes
LEFT JOIN dim_cep c ON c.cep = s.cep
LEFT JOIN cep_conc cc ON cc.cep = s.cep
""")

n = con.execute("SELECT count(*), count(DISTINCT n_aih) FROM fato_internacao").fetchone()
assert n[0] == n[1], f"duplicatas após joins: {n}"
print(f"fato_internacao: {n[0]:,} internações")
print(con.execute("SELECT cep_status, count(*) n, round(100*count(*)/sum(count(*)) over (),1) pct FROM fato_internacao GROUP BY 1 ORDER BY 2 DESC").df().to_string(index=False))
print(con.execute("SELECT round(100*avg(icsap::INT),1) AS pct_icsap FROM fato_internacao").df().to_string(index=False))
con.close()
print(f"Banco salvo em {DB}")
