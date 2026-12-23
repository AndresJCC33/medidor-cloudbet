"""Correspondencia de nombres de equipos entre el Centro de Mando y TriunfoBet.

Se comparan palabra por palabra (no letra por letra del nombre completo): así «Manchester United» y «Manchester City» no
se confunden aunque se parezcan mucho escritos.
"""
import difflib
import re
import unicodedata

RUIDO = {"fc", "cf", "afc", "sc", "ac", "cd", "ud", "club", "de", "del", "la", "the", "1", "sv", "vfb", "vfl", "rc", "ssc", "as",
         "us", "ca", "cs", "sd", "fk", "bk", "if", "kv", "krc", "rsc", "tsg", "fsv", "spvgg", "calcio", "bc", "of", "y", "and"}
# nombres que ningún parecido resuelve (se aplican al texto ya limpio, antes de quitar el ruido)
ALIAS = {
    "inter milan": "internazionale", "inter": "internazionale", "inter de milan": "internazionale", "milan": "acmilan", "ac milan": "acmilan", "paris saint germain": "psg", "paris sg": "psg",
    "bayern munchen": "bayern munich", "cologne": "koln", "fc cologne": "koln", "1 fc koln": "koln", "sporting cp": "sporting lisboa", "sporting": "sporting lisboa",
    "wolverhampton wanderers": "wolverhampton", "wolves": "wolverhampton", "celta vigo b": "celta fortuna", "celta b": "celta fortuna", "standard lieja": "standard liege", "man united": "manchester united", "man utd": "manchester united",
    "man city": "manchester city", "spurs": "tottenham hotspur", "tottenham": "tottenham hotspur", "vitoria sc": "vitoria guimaraes",
    "psv": "psv eindhoven", "az": "az alkmaar", "la clippers": "los angeles clippers", "la lakers": "los angeles lakers",
}

# filiales, juveniles y femenino: si uno lo lleva y el otro no, son equipos distintos aunque el nombre sea el mismo
APARTE = {"b", "ii", "w", "women", "femenino", "fem", "reserves", "castilla", "jong", "u17", "u18", "u19", "u20", "u21", "u23"}


def limpio(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ").replace("'", "").replace("utd", "united")
    p = re.findall(r"[a-z0-9]+", s)
    # «St» al principio es Saint; en medio o al final, State («Missouri St Bears»)
    p = [("saint" if i == 0 else "state") if t == "st" else t for i, t in enumerate(p)]
    return " ".join(p)


def palabras(s):
    t = limpio(s)
    t = ALIAS.get(t, t)
    q = [x for x in t.split() if x not in RUIDO]
    return q or t.split()


def _par(a, b):
    if a == b:
        return 1.0
    corto, largo = sorted((a, b), key=len)
    if len(corto) >= 4 and largo.startswith(corto):
        return 0.92
    r = difflib.SequenceMatcher(None, a, b).ratio()
    return r if r >= 0.8 else 0.0   # menos que eso son palabras distintas


def _sin_sigla(s):
    """«NY Knicks» → «Knicks»: TriunfoBet abrevia la ciudad en los deportes de Estados Unidos."""
    p = str(s or "").split()
    return " ".join(p[1:]) if len(p) >= 2 and re.fullmatch(r"[A-Z]{2,4}", p[0]) and p[0] not in ("FC", "AC", "SC") else s


def parecido(a, b):
    """0 a 1. 1 = mismo nombre; 0.9 = uno contiene al otro («Lakers» / «Los Angeles Lakers»)."""
    v = _parecido(a, b)
    if v < 0.9:
        sa, sb = _sin_sigla(a), _sin_sigla(b)
        if (sa, sb) != (a, b):
            v = max(v, round(_parecido(sa, sb) * 0.98, 4))
    return v


def _parecido(a, b):
    pa, pb = palabras(a), palabras(b)
    if not pa or not pb or APARTE & set(pa) != APARTE & set(pb):
        return 0.0
    if pa == pb or sorted(pa) == sorted(pb) or "".join(pa) == "".join(pb):
        return 1.0
    corto, largo = sorted((pa, pb), key=len)
    libres, suma = list(largo), 0.0
    for x in corto:
        mejor = max(libres, key=lambda y: _par(x, y), default=None)
        v = _par(x, mejor) if mejor else 0.0
        if v:
            libres.remove(mejor)
        suma += v
    cubre = suma / len(corto)
    if cubre >= 0.999:
        return 0.9 if libres else 1.0
    return round(cubre * (0.97 if not libres else 0.9), 4)


def puntaje(local, visita, e_local, e_visita):
    """(puntos, invertido): qué tan seguro es que sean el mismo partido. Manda el equipo que menos se parece."""
    directo = (parecido(local, e_local), parecido(visita, e_visita))
    alreves = (parecido(local, e_visita), parecido(visita, e_local))
    inv = min(alreves) > min(directo)
    a = alreves if inv else directo
    return min(a), max(a), inv
