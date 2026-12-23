"""Prueba la vía pública de cuotas que documenta la guía de Cloudbet (sin clave, sin guardar nada). Uso: medir.yml con modo=publica"""
import collections, urllib.error, urllib.parse, urllib.request
import medidor as M
B = "https://www.cloudbet.com/sports-api/c/v6/sports/competitions/"
def intento(q):
    u = f"{B}soccer-england-premier-league/events?{q}"
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"accept": "application/json", "User-Agent": "medidor/1.0"}), timeout=30).read()
        print("OK", q[-70:], len(r), r[:160])
    except urllib.error.HTTPError as e: print(e.code, q[-70:], e.read()[:250])
mk = "&".join("markets=" + m for m in M.MERCADOS["soccer"].values())
for q in (mk + "&locale=en&include-pretrading=false&limit=1", mk + "&locale=en&limit=1", mk + "&locale=en&limit=10", mk + "&locale=en&limit=20", mk + "&locale=en", "markets=soccer.match_odds&locale=en&limit=1"): intento(q)
for dep, k in (("basketball", "basketball-usa-nba"), ("american-football", "american-football-usa-nfl"), ("ice-hockey", "ice-hockey-usa-nhl"), ("soccer", "soccer-england-premier-league"), ("basketball", "basketball-usa-ncaa"), ("american-football", "american-football-usa-ncaa")):
    q = urllib.parse.urlencode([("markets", m) for m in M.MERCADOS[dep].values()] + [("locale", "en"), ("include-pretrading", "false")])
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
P = M.bajar(M.CENTRO + "precios.json"); n = cr = 0; val = []
for l in P["ligas"]:
    dep = M.deporte_de(l["clave"])
    if not dep or not l["partidos"]: continue
    k = {"basketball_nba": "basketball-usa-nba", "basketball_ncaab": "basketball-usa-ncaa", "americanfootball_nfl": "american-football-usa-nfl", "americanfootball_ncaaf": "american-football-usa-ncaa"}.get(l["clave"])
    if not k: continue
    evs = [e for e in M.bajar(f"{B}{k}/events?" + urllib.parse.urlencode([("markets", m) for m in M.MERCADOS[dep].values()] + [("locale", "en")])).get("events") or [] if e.get("home")]
    for p in l["partidos"]:
        r = M.partido_cb(p, evs); n += 1
        if not r: continue
        x = M.comparar(p, r[0], r[1], M.MERCADOS[dep]); cr += bool(x)
        for o in x: val.append((round(o["cuota"] * o["p"] - 1, 3), l["nombre"], p["local"], o["m"], o["lado"], o["linea"], o["cuota"], o["p"], p.get("act")))
print("CRUCE: partidos", n, "con cuotas comparables", cr, "cuotas", len(val))
if val:
    v = sorted(x[0] for x in val); print("valor mediano", v[len(v)//2], "| 3 % o más:", sum(x >= .03 for x in v))
    for x in sorted(val, reverse=True)[:12]: print("  ", x)
