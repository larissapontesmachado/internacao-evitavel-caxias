"""
Tendência 2023-2026, período em que Caxias expandiu a Saúde da Família.
Compara sempre os mesmos meses (jan-jun), porque os meses mais recentes chegam
incompletos ao SIH (atraso de envio). Acrescenta ao site/dados.json.

Uso: .venv\\Scripts\\python -I src\\07_tendencia.py   (depois de 06_vulnerabilidade.py)
"""
import json
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
JSON = RAIZ / "site" / "dados.json"
con = duckdb.connect(str(RAIZ / "dados" / "caxias.duckdb"), read_only=True)
rec = lambda sql: json.loads(con.execute(sql).df().to_json(orient="records", force_ascii=False))  # noqa: E731
JJ = "month(mes) <= 6"

out = json.loads(JSON.read_text(encoding="utf-8"))
out["tendencia"] = {
    "anual": rec(f"""SELECT year(mes) ano, count(*) total, count(*) FILTER (WHERE icsap) icsap,
                        round(sum(valor) FILTER (WHERE icsap)) valor_icsap,
                        round(100.0*avg((cd_bairro IS NOT NULL)::INT),1) pct_localizado
                     FROM fato_internacao WHERE {JJ} GROUP BY 1 ORDER BY 1"""),
    "mensal": rec("""SELECT strftime(mes,'%Y-%m') mes, count(*) FILTER (WHERE icsap) icsap,
                        mes >= DATE '2026-08-01' provisorio
                     FROM fato_internacao GROUP BY mes ORDER BY mes"""),
    "distritos": rec(f"""SELECT b.distrito_num, b.distrito,
                        count(*) FILTER (WHERE year(mes)=2023) a2023,
                        count(*) FILTER (WHERE year(mes)=2026) a2026
                     FROM fato_internacao f JOIN dim_bairro b USING (cd_bairro)
                     WHERE icsap AND {JJ} GROUP BY 1,2 ORDER BY 1"""),
    "grupos": rec(f"""SELECT i.grupo_nome grupo,
                        count(*) FILTER (WHERE year(mes)=2023) a2023,
                        count(*) FILTER (WHERE year(mes)=2026) a2026
                     FROM fato_internacao f JOIN (SELECT DISTINCT grupo, grupo_nome FROM dim_icsap) i
                       ON i.grupo = f.icsap_grupo
                     WHERE icsap AND {JJ} GROUP BY 1 HAVING count(*) FILTER (WHERE year(mes)=2023) >= 50
                     ORDER BY a2023 DESC"""),
}
JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
t = out["tendencia"]
print("anual:", t["anual"])
print("distritos:", [(d["distrito"], d["a2023"], d["a2026"]) for d in t["distritos"]])
print("grupos:", [(g["grupo"][:22], g["a2023"], g["a2026"]) for g in t["grupos"]])
