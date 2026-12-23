"""Prueba la vía pública de cuotas que documenta la guía de Cloudbet (sin clave, sin guardar nada). Uso: medir.yml con modo=publica"""
import collections, urllib.parse
import medidor as M
B = "https://www.cloudbet.com/sports-api/c/v6/sports/competitions/"
for dep, k in (("basketball", "basketball-usa-nba"), ("american-football", "american-football-usa-nfl"), ("ice-hockey", "ice-hockey-usa-nhl"), ("soccer", "soccer-england-premier-league"), ("basketball", "basketball-usa-ncaa"), ("american-football", "american-football-usa-ncaa")):
    q = urllib.parse.urlencode([("markets", m) for m in M.MERCADOS[dep].values()] + [("locale", "en"), ("include-pretrading", "false"), ("limit", 40)])
    try:
        d = M.bajar(f"{B}{k}/events?{q}")
    except Exception as e:
        print(k, "->", type(e).__name__, str(e)[:120]); continue
    evs = [e for e in d.get("events") or [] if e.get("home")]
    con = [e for e in evs if any(M.selecciones(e, m) for m in M.MERCADOS[dep].values())]
    st = collections.Counter(s.get("status") for e in evs for m in (e.get("markets") or {}).values() for v in m["submarkets"].values() for s in v.get("selections") or [])
    print(k, len(evs), "partidos,", len(con), "con cuotas", dict(st))
    for e in con[:2]:
        print("   ", e.get("startTime") or e.get("cutoffTime"), e["home"]["name"], e["away"]["name"], [(s["outcome"], s["price"], s.get("maxStake")) for s in M.selecciones(e, M.MERCADOS[dep]["ml"])], e.get("status"))
    if evs and not con: print("   ejemplo", str(evs[0].get("markets"))[:300])
