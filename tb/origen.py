"""Extracción de los picks del Centro de Mando.

Vía principal: los mismos archivos que alimentan la página (datos/pick_dale.json y datos/juegos_analisis.json), que son
públicos.
"""
from dataclasses import dataclass, field

from . import mercados, tiempo

NOMBRE_CAT = {"oro": "Pick dorado", "dale": "Pick CTF", "pick": "Pick", "bata": "Batacazo", "prueba": "En prueba"}
ORDEN = {"oro": 0, "dale": 1, "pick": 2, "bata": 3, "prueba": 4}


@dataclass
class Recomendacion:
    juego: str
    cat: str
    deporte: str
    liga: str
    local: str
    visita: str
    inicio: str
    sin_hora: bool
    mercado: str
    lado: str
    linea: float | None
    texto: str                    # como lo escribe el Centro de Mando
    cuota: float | None = None    # la del pick (puede ser de otra casa)
    casa: str = ""
    p: float | None = None        # probabilidad justa que da el Centro de Mando
    url_tb: str = ""
    ref: str = ""
    fuente: str = "datos"

    @property
    def huella(self):
        """Identidad de la apuesta: mismo partido, mercado, lado y línea = la misma, venga de donde venga."""
        ln = "" if self.linea is None else f"{self.linea:g}"
        return "|".join([self.juego, self.mercado, self.lado, ln])

    @property
    def apuesta(self):
        return mercados.escribir(self.mercado, self.lado, self.linea, self.local, self.visita)


@dataclass
class Lectura:
    generado: object = None                       # hora de los datos
    picks: list = field(default_factory=list)
    malos: list = field(default_factory=list)     # (texto, motivo): no se entendieron; no se operan
    fuente: str = "datos"


def _num(x):
    try:
        x = float(x)
        return x if x == x and abs(x) < 1e9 else None
    except (TypeError, ValueError):
        return None


def crear(x, cat, texto, meta, cuota, casa, p, url_tb="", juego=None, ref="", fuente="datos"):
    """Una recomendación completa y coherente, o MercadoDesconocido / ValueError con la razón."""
    falta = [k for k in ("deporte", "inicio", "local", "visita") if not x.get(k)]
    if falta:
        raise ValueError(f"faltan datos: {', '.join(falta)}")
    if not tiempo.leer(x["inicio"]):
        raise ValueError(f"fecha que no se entiende: {x['inicio']}")
    if meta and meta.get("m"):
        sel = mercados.seleccion(meta["m"], meta.get("lado"), meta.get("linea"))
        # el texto que se ve y los datos tienen que decir lo mismo: si no, no se opera
        try:
            leido = mercados.leer_texto(texto, x["local"], x["visita"])
        except mercados.MercadoDesconocido:
            leido = None   # un texto abreviado no invalida los datos
        if leido and leido != sel:
            raise ValueError(f"el texto («{texto}») y los datos ({sel[0]} {sel[1]} {sel[2]}) no dicen lo mismo")
    else:
        sel = mercados.leer_texto(texto, x["local"], x["visita"])
    p, cuota = _num(p), _num(cuota)
    if p is not None and not 0 < p < 1:
        raise ValueError(f"probabilidad fuera de rango: {p}")
    if cuota is not None and cuota <= 1:
        raise ValueError(f"cuota fuera de rango: {cuota}")
    dia = tiempo.dia(tiempo.leer(x["inicio"]))
    return Recomendacion(juego or x.get("juego") or f"{x['deporte']}|{x['local']}|{x['visita']}|{dia}", cat, x["deporte"], x.get("liga") or "",
                         x["local"], x["visita"], tiempo.iso(tiempo.leer(x["inicio"])), bool(x.get("sin_hora")), *sel, str(texto), cuota,
                         casa or "", p, url_tb or "", ref, fuente)


def _unicos(picks):
    """La misma apuesta puede salir como dorado y como CTF: queda una, la de mayor categoría."""
    out = {}
    for r in sorted(picks, key=lambda r: ORDEN[r.cat]):
        out.setdefault(r.huella, r)
    return list(out.values())


def leer_datos(lector, categorias):
    """Lectura de los archivos de la página."""
    doc = lector.json("datos/pick_dale.json")
    if not isinstance(doc, dict) or not isinstance(doc.get("ahora"), list):
        from .red import DatosMalos
        raise DatosMalos("pick_dale.json no tiene la forma esperada")
    L = Lectura(generado=tiempo.leer(doc.get("generado")))
    for x in doc["ahora"]:
        cat = x.get("cat")
        if cat not in categorias or x.get("tipo") == "jugador":
            continue
        try:
            L.picks.append(crear(x, cat, x.get("apuesta"), x.get("meta"), x.get("cuota"), x.get("casa"), x.get("p"), x.get("url_tb"),
                                 ref=x.get("id") or ""))
        except (ValueError, TypeError, AttributeError) as e:
            L.malos.append((f"{x.get('visita')} @ {x.get('local')}: {x.get('apuesta')}", str(e)))
    if "pick" in categorias:
        ja = lector.json("datos/juegos_analisis.json", obligatorio=False) or {}
        for g in ja.get("juegos") or []:
            m = g.get("mejor")
            if not (g.get("apostar") and m) or g.get("en_juego"):
                continue
            try:
                L.picks.append(crear(g, "pick", m.get("apuesta"), m.get("meta"), m.get("cuota"), m.get("casa"), m.get("p"),
                                     (g.get("tb") or {}).get("url"), juego=g.get("id"), ref=f"{g.get('id')}|{m.get('apuesta')}"))
            except (ValueError, TypeError, AttributeError) as e:
                L.malos.append((f"{g.get('visita')} @ {g.get('local')}: {m.get('apuesta')}", str(e)))
    L.picks = _unicos(L.picks)
    return L
