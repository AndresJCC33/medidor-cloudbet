"""Cuenta qué cuotas de Cloudbet vienen abiertas por competencia (sin guardar nada). Uso: medir.yml con modo=formato"""
import collections, os, time, urllib.parse, urllib.request, json
import medidor as M
c = os.environ["CLOUDBET_KEY"].strip()
try: print("equipo en:", json.loads(urllib.request.urlopen("https://ipinfo.io/json", timeout=15).read()).get("country"))
except Exception as e: print("país desconocido", type(e).__name__)
def cuenta(dep, k):
    q = "?" + urllib.parse.urlencode([("markets", m) for m in M.MERCADOS[dep].values()])
    evs = [e for e in M.bajar(f"{M.CLOUDBET}/competitions/{k}{q}", c).get("events") or [] if e.get("home")]
    ab = ce = 0; con = 0
    for e in evs:
        n = [s["status"] for m in (e.get("markets") or {}).values() for v in m["submarkets"].values() for s in v.get("selections") or []]
        a = sum(x == "SELECTION_ENABLED" for x in n); ab += a; ce += len(n) - a; con += a > 0
    return f"{k}: {len(evs)} partidos, {con} con cuotas; {ab} abiertas, {ce} apagadas {dict(collections.Counter(e['status'] for e in evs))}"
fijas = [("basketball", "basketball-usa-nba"), ("american-football", "american-football-usa-nfl"), ("soccer", "soccer-england-premier-league"), ("ice-hockey", "ice-hockey-usa-nhl")]
for vuelta in range(3):
    print("== vuelta", vuelta + 1)
    for d, k in fijas: print("  ", cuenta(d, k))
    time.sleep(25)
for dep in ("soccer", "basketball", "american-football", "ice-hockey"):
    d = M.bajar(f"{M.CLOUDBET}/sports/{dep}", c)
    comps = sorted((x for cat in d["categories"] for x in cat["competitions"] if x.get("eventCount")), key=lambda x: -x["eventCount"])
    print("==", dep, len(comps))
    for x in comps[:14]: print("  ", cuenta(dep, x["key"]))
e = next(x for x in M.bajar(f"{M.CLOUDBET}/competitions/basketball-usa-nba", c)["events"] if x.get("home"))
f = M.bajar(f"{M.CLOUDBET}/events/{e['id']}", c)
n = collections.Counter(s["status"] for m in (f.get("markets") or {}).values() for v in m["submarkets"].values() for s in v.get("selections") or [])
print("un partido NBA completo:", f["status"], len(f.get("markets") or {}), dict(n))
