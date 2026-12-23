"""Muestra la forma de los mercados de Cloudbet (sin guardar nada). Uso: medir.yml con modo=formato"""
import os, urllib.parse
import medidor as M
c = os.environ["CLOUDBET_KEY"].strip()
for dep, liga in (("basketball", "basketball_nba"), ("american-football", "americanfootball_nfl"), ("ice-hockey", "icehockey_nhl"), ("soccer", "soccer_epl")):
    d = M.bajar(f"{M.CLOUDBET}/sports/{dep}", c)
    ks = M.competencias(d, liga); print("##", liga, ks)
    if not ks:
        print([(k["name"], k["key"]) for cat in d["categories"] for k in cat["competitions"]][:20]); continue
    for con in (True, False):
        q = "?" + urllib.parse.urlencode([("markets", m) for m in M.MERCADOS[dep].values()]) if con else ""
        evs = [e for e in M.bajar(f"{M.CLOUDBET}/competitions/{ks[0]}{q}", c).get("events") or [] if e.get("home")]
        if not evs: print("sin eventos"); continue
        e = evs[0]; ms = e.get("markets") or {}
        print("con filtro" if con else "sin filtro", len(evs), e["status"], sorted(ms)[:12])
        for k in M.MERCADOS[dep].values():
            for s, v in list(((ms.get(k) or {}).get("submarkets") or {}).items())[:3]:
                print("  ", k, "|", s, "|", len(v.get("selections") or []), (v.get("selections") or [])[:2])
