"""Mercados en un solo idioma. Cada selección se escribe siempre igual: (mercado, lado, línea).

  ml     ganador        l local · v visita · e empate (fútbol)
  dc     doble oport.   le local o empate · ev empate o visita · lv cualquiera de los dos
  dnb    sin empate     l · v   (empate: se devuelve)
  hcp    hándicap       l · v   línea SIEMPRE la del local («Visita +3.5» → línea −3.5)
  tot    más / menos    o · u   línea del total
  ambos  ambos marcan   si · no
"""
import re

from .nombres import limpio, parecido

NOMBRE = {"ml": "Ganador", "dc": "Doble oportunidad", "dnb": "Empate no válido", "hcp": "Hándicap", "tot": "Más / menos",
          "ambos": "Ambos marcan"}
LADOS = {"ml": ("l", "e", "v"), "dc": ("le", "ev", "lv"), "dnb": ("l", "v"), "hcp": ("l", "v"), "tot": ("o", "u"), "ambos": ("si", "no")}
CON_LINEA = ("hcp", "tot")
EQUIVALE = {"1x2": "ml", "moneyline": "ml", "ganador": "ml", "btts": "ambos", "total": "tot", "spread": "hcp", "handicap": "hcp"}
_NUM = r"([+\-−]?\d+(?:[.,]\d+)?)"


class MercadoDesconocido(ValueError):
    pass


def _f(x):
    return float(str(x).replace("−", "-").replace(",", "."))


def seleccion(mercado, lado, linea=None):
    """Normaliza y comprueba una selección que ya viene en campos."""
    m = EQUIVALE.get(str(mercado).lower(), str(mercado).lower())
    lado = str(lado).lower().replace("sí", "si")
    if m not in LADOS or lado not in LADOS[m]:
        raise MercadoDesconocido(f"mercado o lado que no se conoce: {mercado}/{lado}")
    if m in CON_LINEA:
        if linea is None:
            raise MercadoDesconocido(f"{NOMBRE[m]} sin línea")
        return m, lado, round(_f(linea), 2)
    return m, lado, None


def leer_texto(texto, local, visita):
    """Entiende el texto de un pick («Lakers -4.5», «Más de 2.5 goles», «Celta (sin empate)»…) → (mercado, lado, línea)."""
    t = re.sub(r"\s+", " ", str(texto or "")).strip()
    b = limpio(t)
    m = re.match(rf"^(m[aá]s de|over|alta|menos de|under|baja)\s*{_NUM}\b", t, re.I)
    if m:
        return "tot", "o" if re.match(r"m[aá]s|over|alta", m.group(1), re.I) else "u", _f(m.group(2))
    if b.startswith("ambos"):
        fin = b.split()[-1]
        if fin in ("si", "no"):
            return "ambos", fin, None
        raise MercadoDesconocido(f"no se entiende «{t}»")
    if b in ("empate", "x", "draw"):
        return "ml", "e", None

    def lado_de(n):
        a, c = parecido(n, local), parecido(n, visita)
        if max(a, c) < 0.7 or abs(a - c) < 0.05:
            raise MercadoDesconocido(f"no se sabe qué equipo es «{n}»")
        return "l" if a > c else "v"

    m = re.match(r"^(.*?)\s*\((?:sin empate|empate no v[aá]lido)\)$", t, re.I)
    if m:
        return "dnb", lado_de(m.group(1)), None
    m = re.match(r"^(.*\S)\s+o\s+(\S.*)$", t)
    if m:
        a, c = m.group(1), m.group(2)
        if limpio(a) == "empate":
            a, c = c, a
        if limpio(c) == "empate":
            return "dc", "le" if lado_de(a) == "l" else "ev", None
        if {lado_de(a), lado_de(c)} == {"l", "v"}:
            return "dc", "lv", None
    m = re.match(rf"^(.*\S)\s+\(?([+\-−]\d+(?:[.,]\d+)?)\)?$", t)
    if m:
        lado, ln = lado_de(m.group(1)), _f(m.group(2))
        return "hcp", lado, ln if lado == "l" else -ln
    return "ml", lado_de(re.sub(r"\s+(gana|moneyline|ml)$", "", t, flags=re.I)), None


def escribir(m, lado, linea, local, visita):
    """El texto de una selección, siempre con las mismas palabras."""
    eq = {"l": local, "v": visita}
    if m == "ml":
        return "Empate" if lado == "e" else f"{eq[lado]} gana"
    if m == "dnb":
        return f"{eq[lado]} (sin empate)"
    if m == "dc":
        return {"le": f"{local} o empate", "ev": f"{visita} o empate", "lv": f"{local} o {visita}"}[lado]
    if m == "hcp":
        x = linea if lado == "l" else -linea
        return f"{eq[lado]} {x + 0.0:+g}"
    if m == "tot":
        return f"{'Más' if lado == 'o' else 'Menos'} de {linea:g}"
    return f"Ambos marcan: {'sí' if lado == 'si' else 'no'}"


def cuotas(ev, invertido=False):
    """Todas las selecciones de un evento de TriunfoBet, vistas desde NUESTRO local: {(mercado, lado, línea): cuota}."""
    out, sw = {}, ((lambda a, b: (b, a)) if invertido else (lambda a, b: (a, b)))

    def pon(m, lado, ln, c):
        if c and c > 1:
            out[(m, lado, ln)] = float(c)

    if ev.get("ml"):
        a, e, b = ev["ml"]
        a, b = sw(a, b)
        pon("ml", "l", None, a), pon("ml", "e", None, e), pon("ml", "v", None, b)
    if ev.get("dnb"):
        a, b = sw(*ev["dnb"])
        pon("dnb", "l", None, a), pon("dnb", "v", None, b)
    if ev.get("dc"):
        a, x, b = ev["dc"]
        a, b = sw(a, b)
        pon("dc", "le", None, a), pon("dc", "lv", None, x), pon("dc", "ev", None, b)
    if ev.get("ambos"):
        pon("ambos", "si", None, ev["ambos"][0]), pon("ambos", "no", None, ev["ambos"][1])
    for h in ev.get("hcp") or []:
        if h.get("linea") is not None:
            ln = round(-h["linea"] if invertido else h["linea"], 2) + 0.0
            a, b = sw(h.get("l"), h.get("v"))
            pon("hcp", "l", ln, a), pon("hcp", "v", ln, b)
    for x in ev.get("tot") or []:
        if x.get("linea") is not None:
            pon("tot", "o", round(x["linea"], 2), x.get("o")), pon("tot", "u", round(x["linea"], 2), x.get("u"))
    return out


def margen(todas, m, linea):
    """Suma de probabilidades implícitas del mercado menos 1 (lo que cobra la casa). None si no están todos los lados."""
    if m == "dc":
        return None   # sus lados se pisan: no suma 100 %
    lados = [k for k in todas if k[0] == m and k[2] == linea]
    if len(lados) < 2:
        return None
    return sum(1 / todas[k] for k in lados) - 1


def calificar(m, lado, linea, gl, gv, prorroga=False):
    """GANADA, PERDIDA, DEVUELTA o ANULADA según el marcador. prorroga: fútbol decidido después de los 90 minutos (a los
    90' fue empate y no se sabe el marcador exacto: total, hándicap y ambos marcan se anulan)."""
    si = lambda x: "GANADA" if x else "PERDIDA"  # noqa: E731
    if prorroga:
        if m == "ml":
            return si(lado == "e")
        if m == "dnb":
            return "DEVUELTA"
        if m == "dc":
            return si(lado != "lv")
        return "ANULADA"
    if m == "ml":
        return si({"l": gl > gv, "v": gl < gv, "e": gl == gv}[lado])
    if m == "dnb":
        return "DEVUELTA" if gl == gv else si((gl > gv) == (lado == "l"))
    if m == "dc":
        return si({"le": gl >= gv, "ev": gl <= gv, "lv": gl != gv}[lado])
    if m == "ambos":
        return si((gl > 0 and gv > 0) == (lado == "si"))
    if (linea * 4) % 2:   # línea de cuarto (.25/.75): ganaría o perdería la mitad; el simulador no la juega
        return "ANULADA"
    d = (gl - gv + linea) * (1 if lado == "l" else -1) if m == "hcp" else (gl + gv - linea) * (1 if lado == "o" else -1)
    return "GANADA" if d > 0 else "DEVUELTA" if d == 0 else "PERDIDA"
