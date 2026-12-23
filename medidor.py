"""Medidor de Cloudbet: ¿sus cuotas pagan más que el precio justo de Pinnacle?

Proyecto aparte del Centro de Mando: solo LEE los datos que la página ya publica y las cuotas de Cloudbet (su conexión
oficial de cuotas). No apuesta, no entra a la cuenta y no mueve dinero: solo hace peticiones de lectura.

La clave va en el secreto CLOUDBET_KEY (nunca en el código ni en lo que se imprime).
  python medidor.py probar   → comprueba la clave y qué ligas y partidos encuentra (no guarda nada)
  python medidor.py          → una medición (si la página no tiene precios nuevos, no hace nada)
"""
import collections
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from nombres import puntaje

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, "datos", "medicion.json")
INFORME = os.path.join(AQUI, "INFORME.md")
CENTRO = "https://raw.githubusercontent.com/AndresJCC33/centro-mando-web/main/datos/"
CLOUDBET = "https://sports-api.cloudbet.com/pub/v2/odds"
# Vía pública de cuotas (sin clave), documentada en cloudbet.github.io/wiki («Live Odds Banner Ads», Public Routes). Desde 2026 la
# conexión con clave trae apagadas casi todas las cuotas principales (están rehaciéndola: github.com/cloudbet/docs/discussions/170).
PUBLICA = "https://www.cloudbet.com/sports-api/c/v6/sports/competitions"
CCS = timezone(timedelta(hours=-4))
FRESCO = 25          # minutos: con un precio de Pinnacle más viejo que esto no se compara
CIERRE = 100         # minutos: la última foto de Pinnacle antes del juego cuenta como cierre hasta esta distancia
VALOR = 0.03         # 3 %: la misma regla de tus picks
VALOR_MAX = 0.15     # más que esto casi siempre es un error de cuota o de partido
CUOTA_MAX = 10.0
META = 100           # apuestas con valor y con cierre antes de sacar conclusiones

DEPORTES = {"soccer": "soccer", "basketball": "basketball", "americanfootball": "american-football", "icehockey": "ice-hockey"}
MERCADOS = {
    "soccer": {"ml": "soccer.match_odds", "tot": "soccer.total_goals", "hcp": "soccer.asian_handicap"},
    "basketball": {"ml": "basketball.moneyline", "hcp": "basketball.handicap", "tot": "basketball.totals"},
    "american-football": {"ml": "american_football.moneyline", "hcp": "american_football.handicap", "tot": "american_football.totals"},
    "ice-hockey": {"ml": "ice_hockey.winner", "hcp": "ice_hockey.handicap", "tot": "ice_hockey.totals"},
}
# liga del Centro de Mando → (país o grupo, nombre) en Cloudbet; el partido se confirma después por equipos y hora
LIGAS = {
    "soccer_uefa_champs_league": ("", r"champions league"), "soccer_uefa_europa_league": ("", r"europa league"),
    "soccer_uefa_europa_conference_league": ("", r"conference league"),
    "soccer_epl": ("england", r"premier league"), "soccer_efl_champ": ("england", r"championship"),
    "soccer_england_league1": ("england", r"league (one|1)"), "soccer_england_league2": ("england", r"league (two|2)"),
    "soccer_fa_cup": ("england", r"^fa cup"), "soccer_england_efl_cup": ("england", r"efl cup|league cup|carabao"),
    "soccer_spain_la_liga": ("spain", r"la ?liga(?! ?2)|primera"), "soccer_spain_segunda_division": ("spain", r"la ?liga ?2|segunda"),
    "soccer_spain_copa_del_rey": ("spain", r"copa del rey"), "soccer_germany_bundesliga": ("germany", r"^bundesliga"),
    "soccer_germany_bundesliga2": ("germany", r"^2\.? ?bundesliga|bundesliga 2"), "soccer_germany_dfb_pokal": ("germany", r"pokal"),
    "soccer_italy_serie_a": ("italy", r"serie a"), "soccer_italy_serie_b": ("italy", r"serie b"),
    "soccer_italy_coppa_italia": ("italy", r"coppa italia"), "soccer_france_ligue_one": ("france", r"ligue 1"),
    "soccer_france_ligue_two": ("france", r"ligue 2"), "soccer_france_coupe_de_france": ("france", r"coupe de france"),
    "soccer_greece_super_league": ("greece", r"super league"), "soccer_netherlands_eredivisie": ("netherlands", r"eredivisie"),
    "soccer_argentina_primera_division": ("argentina", r"primera|liga profesional"), "soccer_brazil_campeonato": ("brazil", r"serie a|brasileiro"),
    "soccer_belgium_first_div": ("belgium", r"pro league|first division a"), "soccer_austria_bundesliga": ("austria", r"bundesliga"),
    "soccer_denmark_superliga": ("denmark", r"superlig"), "soccer_mexico_ligamx": ("mexico", r"liga mx|primera"),
    "soccer_japan_j_league": ("japan", r"j\.? ?1|j\.? ?league"), "soccer_turkey_super_league": ("turk", r"super lig"),
    "soccer_portugal_primeira_liga": ("portugal", r"primeira|liga portugal(?! ?2)"), "soccer_spl": ("scotland", r"premiership"),
    "soccer_switzerland_superleague": ("switzerland", r"super league"), "soccer_saudi_arabia_pro_league": ("saudi", r"pro(fessional)? league"),
    "basketball_nba": ("", r"^nba"), "basketball_ncaab": ("", r"ncaa"), "icehockey_nhl": ("", r"^nhl"),
    "americanfootball_nfl": ("", r"^nfl"), "americanfootball_ncaaf": ("", r"ncaa|college"),
}
APARTE = re.compile(r"women|femen|\bw\b|u-?1\d|u-?2\d|youth|reserve|simulated|srl|e-?soccer|cyber|2k|virtual|outright|northern|southern|draft", re.I)


class SinClave(Exception):
    pass


def hora(s):
    d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def bajar(url, clave=None):
    """Solo lectura (GET). Si falla, el mensaje nunca lleva la clave."""
    h = {"accept": "application/json", "User-Agent": "medidor/1.0"}
    if clave:
        h["X-API-Key"] = clave
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=40) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        que = {401: "la clave no es válida", 403: "acceso denegado (clave o ubicación)", 429: "demasiadas consultas"}.get(e.code, "error")
        raise RuntimeError(f"{que} (HTTP {e.code}) en {urllib.parse.urlsplit(url).path}") from None


def cuotas_publicas(k, mercados):
    return bajar(f"{PUBLICA}/{urllib.parse.quote(k)}/events?" + urllib.parse.urlencode([("markets", m) for m in mercados] + [("locale", "en")]))


def cuotas_con_clave(k, mercados, clave):
    return bajar(f"{CLOUDBET}/competitions/{urllib.parse.quote(k)}?" + urllib.parse.urlencode([("markets", m) for m in mercados]), clave)


def abiertas(eventos, mercados):
    """(partidos con alguna cuota abierta, partidos)"""
    ev = [e for e in eventos if e.get("home") and e.get("status") == "TRADING"]
    return sum(any(selecciones(e, m) for m in mercados) for e in ev), len(ev)


def deporte_de(clave_liga):
    return DEPORTES.get(clave_liga.split("_")[0])


def competencias(doc, clave_liga):
    """Claves de las competencias de Cloudbet que pueden ser esa liga."""
    if clave_liga not in LIGAS:
        return []
    pais, patron = LIGAS[clave_liga]
    out = []
    for cat in doc.get("categories") or []:
        c = f"{cat.get('name', '')} {cat.get('key', '')}".lower()
        for k in cat.get("competitions") or []:
            n = str(k.get("name") or "").lower().strip()
            if (not pais or pais in c) and re.search(patron, n) and not APARTE.search(n) and k.get("eventCount", 1):
                out.append(k["key"])
    return out


def param(sel, nombre):
    v = urllib.parse.parse_qs(sel.get("params") or "").get(nombre)
    try:
        return float(v[0]) if v else None
    except ValueError:
        return None


def selecciones(ev, clave_mercado):
    """Selecciones abiertas del partido completo (con prórroga en EE. UU.; 90 minutos en el fútbol)."""
    subs = ((ev.get("markets") or {}).get(clave_mercado) or {}).get("submarkets") or {}
    for k in ("period=ot&period=ft", "period=ft&period=ot", "period=ot&period=ft&period=ps", "period=ft", ""):
        if k in subs:
            elegido = subs[k]
            break
    else:
        completos = [s for k, s in subs.items() if "period=ft" in k]
        elegido = completos[0] if len(completos) == 1 else {}
    return [s for s in elegido.get("selections") or [] if s.get("status", "SELECTION_ENABLED") == "SELECTION_ENABLED"
            and s.get("side", "BACK") in ("BACK", None) and float(s.get("price") or 0) > 1]


def partido_cb(p, eventos):
    """El evento de Cloudbet que es ese partido (equipos y hora), o None. Si hay duda, None."""
    ini, notas = hora(p["inicio"]), []
    for e in eventos:
        if not e.get("home") or not e.get("away") or e.get("status") != "TRADING":
            continue
        t = e.get("startTime") or e.get("cutoffTime")
        if not t or abs((hora(t) - ini).total_seconds()) > 5400:
            continue
        peor, mejor, inv = puntaje(p["local"], p["visita"], e["home"].get("name"), e["away"].get("name"))
        notas.append((peor, mejor, inv, e))
    notas.sort(key=lambda x: (-x[0], -x[1]))
    if not notas or notas[0][0] < 0.8 or (len(notas) > 1 and notas[0][0] - notas[1][0] < 0.08):
        return None
    return notas[0][3], notas[0][2]


def direccion(mercado, s):
    """Dirección de una apuesta en Cloudbet: mercado/resultado?parámetros, con los parámetros tal como ellos los escriben."""
    return f"{mercado}/{s['outcome']}" + (f"?{s['params']}" if s.get("params") else "")


def comparar(p, ev, inv, mer):
    """[{m, lado, linea, cuota, p, max}] con la MISMA apuesta en los dos lados."""
    out = []
    lado_cb = {"home": "v", "away": "l"} if inv else {"home": "l", "away": "v"}
    justa = {("l" if x["clave"] == p["local"] else "v" if x["clave"] == p["visita"] else "e"): x["p"] for x in p.get("lados") or []}
    sel = selecciones(ev, mer["ml"])
    if justa and len(sel) == len(justa):   # mismo número de opciones: con o sin empate en los dos lados
        for s in sel:
            l = "e" if s["outcome"] == "draw" else lado_cb.get(s["outcome"])
            if l in justa:
                out.append(dict(m="ml", lado=l, linea=None, cuota=float(s["price"]), p=justa[l], max=s.get("maxStake"), url=direccion(mer["ml"], s)))
    h = p.get("hcp")
    if h:
        for s in selecciones(ev, mer["hcp"]):
            ln, l = param(s, "handicap"), lado_cb.get(s["outcome"])
            # el parámetro es el hándicap del local de Cloudbet, igual para los dos lados
            if ln is not None and l and (-ln if inv else ln) == h["linea"] and float(h["linea"] * 2).is_integer():
                out.append(dict(m="hcp", lado=l, linea=h["linea"], cuota=float(s["price"]), p=h["p_local"] if l == "l" else round(1 - h["p_local"], 4),
                                max=s.get("maxStake"), url=direccion(mer["hcp"], s)))
    t = p.get("tot")
    if t:
        for s in selecciones(ev, mer["tot"]):
            if param(s, "total") == t["linea"] and s["outcome"] in ("over", "under"):
                out.append(dict(m="tot", lado="o" if s["outcome"] == "over" else "u", linea=t["linea"], cuota=float(s["price"]),
                                p=t["p_over"] if s["outcome"] == "over" else round(1 - t["p_over"], 4), max=s.get("maxStake"), url=direccion(mer["tot"], s)))
    return out


def p_ahora(p, o):
    if o["m"] == "ml":
        cl = {"l": p["local"], "v": p["visita"], "e": "Draw"}[o["lado"]]
        return next((x["p"] for x in p.get("lados") or [] if x["clave"] == cl), None)
    z = p.get(o["m"])
    if not z or z["linea"] != o["linea"]:
        return None
    b = z["p_local"] if o["m"] == "hcp" else z["p_over"]
    return b if o["lado"] in ("l", "o") else round(1 - b, 4)


def medir(precios, doc, traer_deporte, traer_competencia, ahora):
    """Actualiza doc con esta medición. Devuelve un resumen de lo que encontró."""
    obs, res = doc.setdefault("obs", {}), collections.Counter()
    vistos, deportes, eventos = [], {}, {}
    for l in precios.get("ligas") or []:
        dep = deporte_de(l["clave"])
        if not dep:
            continue
        for p in l.get("partidos") or []:
            ini, act = hora(p["inicio"]), hora(p.get("act") or precios["generado"])
            if act >= ini:
                continue
            # cierre: el último precio de Pinnacle de esa misma apuesta antes del juego
            for o in obs.get(p["id"], {}).get("ap", {}).values():
                q = p_ahora(p, o)
                if q and act.isoformat() >= o.get("tc", ""):
                    o["pc"], o["tc"] = q, act.isoformat()
            if ini <= ahora or (ahora - act).total_seconds() > FRESCO * 60:
                continue
            res["partidos con Pinnacle fresco"] += 1
            if dep not in deportes:
                deportes[dep] = traer_deporte(dep)
            if l["clave"] not in eventos:
                eventos[l["clave"]] = [e for k in competencias(deportes[dep], l["clave"]) for e in (traer_competencia(k, list(MERCADOS[dep].values())).get("events") or [])]
                if not eventos[l["clave"]]:
                    res[f"sin liga en Cloudbet: {l['nombre']}"] += 1
            r = partido_cb(p, eventos[l["clave"]])
            if not r:
                res["no hallados en Cloudbet"] += 1
                continue
            res["hallados"] += 1
            vistos.append((l["nombre"], p["local"], p["visita"], r[0]["home"]["name"], r[0]["away"]["name"]))
            for o in comparar(p, r[0], r[1], MERCADOS[dep]):
                res["cuotas comparadas"] += 1
                ev_ = o["cuota"] * o["p"] - 1
                g = obs.setdefault(p["id"], {"dep": l["deporte"], "liga": l["nombre"], "ini": p["inicio"], "j": f"{p['local']} vs {p['visita']}", "ap": {}})
                base = f"{o['m']}|{o['lado']}|{o['linea']}"
                o.pop("url")
                nueva = dict(o, ev=round(ev_, 4), t=ahora.isoformat(), pc=o["p"], tc=act.isoformat())
                g["ap"].setdefault(base, nueva)                       # la primera vez que se vio esa cuota
                if VALOR <= ev_ <= VALOR_MAX and o["cuota"] <= CUOTA_MAX and base + "|valor" not in g["ap"]:
                    g["ap"][base + "|valor"] = dict(nueva, valor=True)   # la primera vez que pagó 3 % o más
                    res["con 3 % o más de valor"] += 1
    doc["generado"], doc["precios"] = ahora.isoformat(), precios["generado"]
    return res, vistos


def estadistica(doc, filtro, ahora):
    """Valor contra el cierre: promedio por partido (varias apuestas de un partido no son independientes) y margen al 95 %."""
    porj, n, sin = collections.defaultdict(list), 0, 0
    for k, g in doc.get("obs", {}).items():
        ini = hora(g["ini"])
        if ini > ahora:
            continue
        for a in g["ap"].values():
            if not filtro(g, a):
                continue
            if hora(a["tc"]) <= hora(a["t"]) or (ini - hora(a["tc"])).total_seconds() > CIERRE * 60:
                sin += 1     # no hubo un precio posterior cerca del juego (o la línea cambió): no se puede medir
                continue
            n += 1
            porj[k].append((a["cuota"] * a["p"] - 1, a["cuota"] * a["pc"] - 1))
    if not porj:
        return dict(n=0, juegos=0, sin=sin)
    m = [sum(x[1] for x in v) / len(v) for v in porj.values()]
    e = [sum(x[0] for x in v) / len(v) for v in porj.values()]
    med = sum(m) / len(m)
    de = math.sqrt(sum((x - med) ** 2 for x in m) / (len(m) - 1)) if len(m) > 1 else None
    return dict(n=n, juegos=len(m), sin=sin, salida=sum(e) / len(e), cierre=med, margen=1.96 * de / math.sqrt(len(m)) if de is not None else None)


def informe(doc, ahora):
    f = lambda x: f"{x * 100:+.1f} %".replace(".", ",")
    filas = [("Todas las cuotas", lambda g, a: not a.get("valor")), ("Con 3 % o más de valor", lambda g, a: bool(a.get("valor")))]
    filas += [(f"— {n}", lambda g, a, m=m: bool(a.get("valor")) and a["m"] == m) for m, n in (("ml", "ganador"), ("hcp", "hándicap"), ("tot", "total"))]
    filas += [(f"— {d}", lambda g, a, d=d: bool(a.get("valor")) and g["dep"] == d) for d in sorted({g["dep"] for g in doc.get("obs", {}).values()})]
    t = ["# Cloudbet contra el precio justo de Pinnacle", "", f"Actualizado: {ahora.astimezone(CCS):%d-%m-%Y %H:%M} (Caracas)", "",
         "| Grupo | Apuestas | Partidos | Valor al verla | Valor contra el cierre | Sin cierre |", "|---|---|---|---|---|---|"]
    for nom, fi in filas:
        s = estadistica(doc, fi, ahora)
        c = "—" if not s["n"] else f(s["cierre"]) + (f" (±{s['margen'] * 100:.1f})".replace(".", ",") if s["margen"] is not None else "")
        t.append(f"| {nom} | {s['n']} | {s['juegos']} | {f(s['salida']) if s['n'] else '—'} | {c} | {s['sin']} |")
    s = estadistica(doc, filas[1][1], ahora)
    if s["n"] < META:
        ver = f"Faltan datos: {s['n']} de {META} apuestas con valor medidas."
    elif s["margen"] is not None and s["cierre"] - s["margen"] > 0:
        ver = "Hay valor: el promedio contra el cierre queda por encima de cero incluso con el margen de error."
    elif s["margen"] is not None and s["cierre"] + s["margen"] < 0:
        ver = "No hay valor: el promedio contra el cierre queda por debajo de cero."
    else:
        ver = "Todavía no se distingue de cero: no alcanza para apostar dinero."
    c = (doc.get("conexion") or [None])[-1]
    con = f"Conexión para apostar ({c['dia']}): {c['abiertos']} de {c['partidos']} partidos de NBA, NFL, NHL y Premier con cuotas abiertas." if c else ""
    return "\n".join(t + ["", f"**{ver}**", "", con, ""])


def podar(doc, ahora, dias=120):
    doc["obs"] = {k: g for k, g in doc.get("obs", {}).items() if hora(g["ini"]) > ahora - timedelta(days=dias)}


def principal(modo=""):
    clave = (os.environ.get("CLOUDBET_KEY") or "").strip()
    if not clave:
        raise SinClave("falta el secreto CLOUDBET_KEY")
    ahora = datetime.now(timezone.utc)
    precios = bajar(CENTRO + "precios.json")
    doc = json.load(open(SALIDA, encoding="utf-8")) if os.path.exists(SALIDA) else {}
    if modo != "probar" and doc.get("precios") == precios["generado"]:
        print("sin precios nuevos en la página: nada que medir")
        return
    dep = lambda k: bajar(f"{CLOUDBET}/sports/{k}", clave)
    com = cuotas_publicas
    if modo == "probar":
        ds = bajar(f"{CLOUDBET}/sports", clave).get("sports") or []
        print("clave correcta;", len(ds), "deportes")
        for p in (x for l in precios["ligas"] for x in l["partidos"]):
            p["act"] = ahora.isoformat()     # solo para probar el emparejamiento; no se guarda
    res, vistos = medir(precios, doc, dep, com, ahora)
    for k, v in res.items():
        print(f"{k}: {v}")
    if modo == "probar":
        for v in vistos[:25]:
            print("  ", " | ".join(v))
        return
    # una vez al día: ¿la conexión para apostar ya trae abiertas las cuotas principales?
    hoy = ahora.astimezone(CCS).date().isoformat()
    if (doc.get("conexion") or [{}])[-1].get("dia") != hoy:
        try:
            a = n = 0
            for d, k in (("basketball", "basketball-usa-nba"), ("american-football", "american-football-usa-nfl"), ("ice-hockey", "ice-hockey-usa-nhl"), ("soccer", "soccer-england-premier-league")):
                x, y = abiertas(cuotas_con_clave(k, list(MERCADOS[d].values()), clave).get("events") or [], MERCADOS[d].values())
                a, n = a + x, n + y
            doc["conexion"] = ((doc.get("conexion") or []) + [dict(dia=hoy, abiertos=a, partidos=n)])[-60:]
        except RuntimeError as e:
            print("conexión para apostar:", e)
    podar(doc, ahora)
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    with open(SALIDA, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, separators=(",", ":"))
    with open(INFORME, "w", encoding="utf-8") as fh:
        fh.write(informe(doc, ahora))


if __name__ == "__main__":
    try:
        principal(sys.argv[1] if len(sys.argv) > 1 else "")
    except (SinClave, RuntimeError) as e:
        print("No se pudo:", e)
        sys.exit(1)
