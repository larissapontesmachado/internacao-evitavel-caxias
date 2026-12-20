"""
Mapa dos bairros de Duque de Caxias (malha de bairros do Censo 2022, IBGE) em SVG.
Lê o shapefile com pyshp, projeta (equiretangular com correção da latitude),
simplifica (Douglas-Peucker) e grava os caminhos SVG em site/dados.json ("mapa").

Entrada: dados_brutos/malha/RJ_bairros_CD2022.shp
  https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/
  malhas_de_setores_censitarios__divisoes_intramunicipais/censo_2022/bairros/shp/UF/
Uso: .venv\\Scripts\\python -I src\\10_mapa.py
"""
import json
import math
from pathlib import Path

import shapefile

RAIZ = Path(__file__).resolve().parent.parent
JSON = RAIZ / "site" / "dados.json"
W, TOL = 600, 0.6          # largura do SVG e tolerância da simplificação (px)

r = shapefile.Reader(str(RAIZ / "dados_brutos" / "malha" / "RJ_bairros_CD2022.shp"), encoding="utf-8")
regs = [s for s in r.iterShapeRecords() if s.record["CD_BAIRRO"].startswith("3301702")]
pts = [p for s in regs for p in s.shape.points]
x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
k = math.cos(math.radians((y0 + y1) / 2))
esc = W / ((x1 - x0) * k)
H = round((y1 - y0) * esc)
proj = lambda p: ((p[0] - x0) * k * esc, (y1 - p[1]) * esc)  # noqa: E731


def dp(pl, tol):
    if len(pl) < 3:
        return pl
    (ax, ay), (bx, by) = pl[0], pl[-1]
    dx, dy = bx - ax, by - ay
    n = math.hypot(dx, dy) or 1e-9
    i, dm = 0, 0.0
    for j in range(1, len(pl) - 1):
        d = abs(dy * (pl[j][0] - ax) - dx * (pl[j][1] - ay)) / n
        if d > dm:
            i, dm = j, d
    if dm <= tol:
        return [pl[0], pl[-1]]
    return dp(pl[: i + 1], tol)[:-1] + dp(pl[i:], tol)


out = json.loads(JSON.read_text(encoding="utf-8"))
mapa = []
for s in regs:
    partes = list(s.shape.parts) + [len(s.shape.points)]
    d = ""
    for a, b in zip(partes, partes[1:]):
        bruto = [proj(p) for p in s.shape.points[a:b]]
        m = len(bruto) // 2          # anel fechado: simplifica as duas metades
        anel = dp(bruto[: m + 1], TOL)[:-1] + dp(bruto[m:], TOL)
        if len(anel) >= 4:
            d += "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in anel[:-1]) + "Z"
    cx = sum(proj(p)[0] for p in s.shape.points) / len(s.shape.points)
    cy = sum(proj(p)[1] for p in s.shape.points) / len(s.shape.points)
    mapa.append({"cd_bairro": s.record["CD_BAIRRO"], "d": d, "cx": round(cx, 1), "cy": round(cy, 1)})
out["mapa"] = {"w": W, "h": H, "bairros": mapa}
JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(len(mapa), "bairros", W, "x", H, "|", sum(len(m["d"]) for m in mapa) // 1024, "KB de caminhos")
