"""Aviso al terminar un juego: el pick se dio o no, y los juegos que Andrés marca con la campana (24-dic).

El marcador sale de ESPN (statsapi.mlb.com para la LVBP): gratis y sin claves. Se mira cada minuto, y cada 15 segundos al final del
juego. Un final se da por bueno cuando dos lecturas seguidas dicen lo mismo, por si corrigen la última jugada.
La campana abre un pedido en GitHub: solo vale si es de Andrés y de un juego que publica el Centro de Mando.
"""
import json
import re
import urllib.request

from tb import mercados
from tb.red import AGENTE

ESPN = "https://site.api.espn.com/apis/site/v2/sports/"
MLB = "https://statsapi.mlb.com/api/v1/schedule?hydrate=linescore&gamePk="
DOS = ("Trail Blazers", "Blue Jackets", "Maple Leafs", "Golden Knights", "Red Wings")


def juego_mlb(j):
    """Un juego pospuesto vuelve con dos fechas y la vieja («Postponed») viene primero: vale la última que no se pospuso (27-dic, Caribes–Bravos)."""
    xs = [g for d in j["dates"] for g in d.get("games") or []]
    return ([g for g in xs if "postpon" not in ((g.get("status") or {}).get("detailedState") or "").lower()] or xs)[-1]


def bajar(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENTE}), timeout=12) as r:
        return json.loads(r.read(5_000_000))


def corto(dep, n):
    if dep in ("NBA", "NFL", "NHL"):
        return next((d for d in DOS if n.endswith(d)), n.split()[-1])
    if dep in ("LVBP", "LIDOM", "LMP"):
        return "La Guaira" if "La Guaira" in n else n.split()[0]
    return n


def leer(enlace, abrir=bajar):
    """{fase: pre|vivo|cerca|final|suspendido, l, v, pro, l90, v90}. enlace: «ruta/evento» o «mlb/juego»; con «!» van al revés."""
    inv, e = enlace.startswith("!"), enlace.lstrip("!")
    ruta, ev = e.rsplit("/", 1)
    if ruta == "mlb":
        g = juego_mlb(abrir(MLB + ev))
        f, q = g["status"], g.get("linescore") or {}
        t = "Preview" if re.match("Warmup|Pre-Game|Delayed Start", f.get("detailedState") or "") else f.get("abstractGameState")
        jugado = t == "Final" and not re.search("postpon|cancel|suspend", f.get("detailedState") or "", re.I)
        fase = "final" if jugado else "suspendido" if t == "Final" else "pre" if t != "Live" else "cerca" if (q.get("currentInning") or 0) >= 9 else "vivo"
        h, a = (g["teams"][k].get("score") or 0 for k in ("home", "away"))
        o = dict(fase=fase, l=h, v=a, pro=False, l90=None, v90=None)
    else:
        j = abrir(f"{ESPN}{ruta}/scoreboard/{ev}")
        c = j["competitions"][0]
        s = c.get("status") or j["status"]
        t, n = s["type"], s.get("period") or 0
        eq = {x["homeAway"]: x for x in c["competitors"]}
        p = {k: int(float(eq[k].get("score") or 0)) for k in ("home", "away")}
        ult = 2 if ruta.startswith("soccer") or ruta.endswith("mens-college-basketball") else 3 if ruta.startswith("hockey") else 4
        fase = "pre" if t["state"] == "pre" else ("cerca" if n >= ult else "vivo") if t["state"] == "in" else "final" if t.get("completed") else "suspendido"
        pro = ruta.startswith("soccer") and bool(re.search("AET|PEN|OVERTIME|EXTRA|SHOOTOUT", t.get("name") or ""))
        o = dict(fase=fase, l=p["home"], v=p["away"], pro=pro, l90=None, v90=None)
        if pro:       # las apuestas de fútbol son a 90 minutos: los goles de los dos tiempos
            x = [[int(float(y.get("value") or 0)) for y in (eq[k].get("linescores") or [])[:2]] for k in ("home", "away")]
            if all(len(y) == 2 for y in x):
                o.update(l90=sum(x[0]), v90=sum(x[1]))
    if inv:
        o.update(l=o["v"], v=o["l"], l90=o["v90"], v90=o["l90"])
    return o


def se_dio(m, lado, linea, dep, o):
    """GANADA, PERDIDA, DEVUELTA o ANULADA; None si el mercado no se conoce."""
    m = "ml" if m == "1x2" else m
    if m not in ("ml", "hcp", "tot", "dnb", "dc", "ambos") or m in ("hcp", "tot") and linea is None:
        return None
    if o["pro"] and o["l90"] is None:
        return mercados.calificar(m, lado, linea, o["l"], o["v"], True)
    l, v = (o["l90"], o["v90"]) if o["pro"] else (o["l"], o["v"])
    if m == "ml" and l == v and dep != "Fútbol":
        return "DEVUELTA"
    return mercados.calificar(m, lado, linea, l, v)


def espanol(t):
    t = re.sub(r"^Alta (?=\d)", "Más de ", re.sub(r"^Baja (?=\d)", "Menos de ", str(t)))
    return t.replace("Over ", "Más de ").replace("Under ", "Menos de ")


def pagina_juego():
    return "https://andresjcc33.github.io/centro-mando-web/#analisis"


RES = {"GANADA": ("✅", "Se dio"), "PERDIDA": ("❌", "No se dio"), "DEVUELTA": ("⚪", "Devuelta"), "ANULADA": ("⚪", "Nula")}


def resumen(g, o, a, b):
    """«Final · NBA · Ganó Spurs por 2 · Total 184»; en fútbol sin diferencia ni total."""
    l, v, fut = o["l"], o["v"], g["deporte"] == "Fútbol"
    q = "Empate" if l == v else f"Ganó {a if l > v else b}" + ("" if fut else f" por {abs(l - v)}")
    return " · ".join(["Final", g["liga"].split(" · ")[-1], q] + ([] if fut else [f"Total {l + v}"]))


def mensaje(g, o, picks, cuenta=""):
    """(título, texto). g: {deporte, liga, local, visita}; picks: [(apuesta, resultado, unidades o None)] ya calificados."""
    a, b = (corto(g["deporte"], g[k]) for k in ("local", "visita"))
    m = f"{a} {o['l']} – {o['v']} {b}"
    if o["fase"] == "suspendido":
        return "⏸ Aplazado o suspendido", f"{a} – {b}\nSi sigue hoy, te aviso el final." + ("\nRevisa cómo queda tu apuesta en TriunfoBet." if picks else "")
    m += f" (90 min: {o['l90']} – {o['v90']})" if o["pro"] and o["l90"] is not None else ""
    pinta = lambda t: next((t.replace(g[k], c) for k, c in (("local", a), ("visita", b)) if g[k] in t), t)  # noqa: E731
    un = lambda u: "" if u is None else f" · {u:+.2f} u".replace(".", ",").replace("-", "−")  # noqa: E731
    fs = [(RES[r], pinta(espanol(ap)), un(u)) for ap, r, u in picks]
    if not fs:
        return m, resumen(g, o, a, b)
    if len(fs) == 1:
        (ic, d), ap, u = fs[0]
        return f"{ic} {d}: {ap}", f"Final: {m}{u}{cuenta}"
    return m, "\n".join(f"{ic} {ap}{u}" for (ic, _), ap, u in fs) + cuenta
