"""Qué partidos traen cuotas abiertas en Cloudbet y cuáles cruzan con los de la página (sin guardar nada). Uso: medir.yml con modo=formato"""
import collections, os, urllib.parse
from datetime import datetime, timezone
import medidor as M
c = os.environ["CLOUDBET_KEY"].strip(); ahora = datetime.now(timezone.utc)
P = M.bajar(M.CENTRO + "precios.json"); print("precios de", P["generado"])
tot = collections.Counter()
for l in P["ligas"]:
    dep = M.deporte_de(l["clave"])
    if not dep: continue
    d = M.bajar(f"{M.CLOUDBET}/sports/{dep}", c) if dep not in globals().setdefault("D", {}) else D[dep]; D[dep] = d
    evs = []
    for k in M.competencias(d, l["clave"]):
        q = "?" + urllib.parse.urlencode([("markets", m) for m in M.MERCADOS[dep].values()])
        evs += [e for e in M.bajar(f"{M.CLOUDBET}/competitions/{k}{q}", c).get("events") or [] if e.get("home")]
    ab = []
    for e in evs:
        n = sum(len(M.selecciones(e, k)) for k in M.MERCADOS[dep].values())
        if n: ab.append((round((M.hora(e.get("startTime") or e["cutoffTime"]) - ahora).total_seconds() / 3600, 1), e["home"]["name"], e["away"]["name"], n))
    sel = 0
    for p in l["partidos"]:
        r = M.partido_cb(p, evs)
        if r: sel += len(M.comparar(p, r[0], r[1], M.MERCADOS[dep]))
    if evs: print(f"{l['nombre']}: Cloudbet {len(evs)} partidos, {len(ab)} con cuotas | página {len(l['partidos'])} | cuotas que cruzan {sel} |", sorted(ab)[:6], sorted(round((M.hora(e.get('startTime') or e['cutoffTime']) - ahora).total_seconds() / 3600, 1) for e in evs)[:6])
    tot.update(evs=len(evs), ab=len(ab), sel=sel)
print("TOTAL", dict(tot))
