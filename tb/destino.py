"""Cartelera de TriunfoBet: eventos, mercados y cuotas públicas, y el evento que corresponde a cada recomendación.

Las cuotas vienen de datos/triunfobet.json, que el Centro de Mando actualiza cada 10 minutos leyendo lo que TriunfoBet
muestra a cualquier visitante sin cuenta. Este módulo solo lee: no hay inicio de sesión ni envío de apuestas.
"""
import re
from dataclasses import dataclass

from . import mercados, nombres, tiempo
from .red import DatosMalos

# deporte del Centro de Mando → deporte de TriunfoBet y palabras que debe llevar el torneo
DEPORTE = {"NBA": ("Baloncesto", ("nba",)), "NCAAB": ("Baloncesto", ("ncaa",)), "NHL": ("Hockey", ("nhl",)),
           "NFL": ("Fútbol americano", ("nfl",)), "NCAAF": ("Fútbol americano", ("ncaa",)), "MLB": ("Béisbol", ("mlb",)),
           "LVBP": ("Béisbol", ("lvbp", "venezuela", "profesional")), "LIDOM": ("Béisbol", ("dominicana", "lidom")),
           "LMP": ("Béisbol", ("méxico", "mexico", "lmp", "pacífico", "pacifico")), "Fútbol": ("Fútbol", ())}


@dataclass
class Evento:
    id: str
    deporte: str
    torneo: str
    inicio: object
    local: str
    visita: str
    url: str
    crudo: dict

    @property
    def nombre(self):
        return f"{self.local} vs. {self.visita}"


@dataclass
class Cartelera:
    generado: object
    eventos: list


@dataclass
class Hallazgo:
    evento: Evento | None = None
    invertido: bool = False
    puntos: float = 0.0
    segundo: float = 0.0
    motivo: str = ""


def leer(lector):
    doc = lector.json("datos/triunfobet.json")
    if not isinstance(doc, dict) or not isinstance(doc.get("eventos"), list):
        raise DatosMalos("triunfobet.json no tiene la forma esperada")
    evs = []
    for e in doc["eventos"]:
        ini = tiempo.leer(e.get("inicio"))
        if not (ini and e.get("id") and e.get("local") and e.get("visita")):
            continue
        ruta = (f"/sport/{e['sid']}/category/{e['cat']}/championship/{e['champ']}" if e.get("sid") and e.get("cat") and e.get("champ") else "")
        evs.append(Evento(str(e["id"]), e.get("dep", ""), f"{e.get('torneo', '')} {e.get('pais', '')}".strip(), ini, e["local"], e["visita"],
                          f"https://triunfobet.com/altenar#{ruta}/event/{e['id']}", e))
    return Cartelera(tiempo.leer(doc.get("generado")), evs)


def id_de(url):
    m = re.search(r"/event/(\d+)", url or "")
    return m.group(1) if m else None


def buscar(r, cartelera, cfg):
    """El evento de la recomendación. Exige deporte, torneo, hora y los DOS equipos; si hay dos candidatos parecidos, ninguno."""
    dep, torneo = DEPORTE.get(r.deporte, (None, ()))
    if not dep:
        return Hallazgo(motivo=f"deporte sin equivalencia: {r.deporte}")
    ini, tol = tiempo.leer(r.inicio), cfg["validacion.tolerancia_hora_min"]
    cand = []
    for e in cartelera.eventos:
        if e.deporte != dep or (torneo and not any(t in e.torneo.lower() for t in torneo)):
            continue
        if (tiempo.dia(e.inicio) != tiempo.dia(ini)) if r.sin_hora else abs(tiempo.minutos(e.inicio, ini)) > tol:
            continue
        bajo, alto, inv = nombres.puntaje(r.local, r.visita, e.local, e.visita)
        cand.append((bajo, alto, inv, e))
    cand.sort(key=lambda t: (-t[0], -t[1]))
    if not cand:
        return Hallazgo(motivo="no está en la cartelera de TriunfoBet a esa hora")
    bajo, alto, inv, e = cand[0]
    segundo = cand[1][0] if len(cand) > 1 else 0.0
    H = Hallazgo(e, inv, bajo, segundo)
    esperado = id_de(r.url_tb)
    # dos pruebas distintas también valen: el enlace del pick lleva a ESTE evento y un equipo coincide del todo
    # («Austin Peay Governors» / «Austin Peay State»)
    enlace = esperado == e.id and alto >= 0.9 and bajo >= 0.3
    if bajo < cfg["validacion.parecido_minimo"] and not enlace:
        return Hallazgo(None, False, bajo, segundo, f"el más parecido es «{e.nombre}» ({bajo:.0%}): no alcanza")
    if bajo - segundo < cfg["validacion.ventaja_minima"]:
        return Hallazgo(None, False, bajo, segundo, "hay dos partidos muy parecidos: dudoso")
    if esperado and esperado != e.id:
        return Hallazgo(None, False, bajo, segundo, f"el pick apunta al evento {esperado} y por nombres sale el {e.id}")
    return H


def cuotas(h):
    return mercados.cuotas(h.evento.crudo, h.invertido)
