"""Avisos de TriunfoBet: pick → validador → aviso al teléfono con cuota mínima y enlace → tú la pones → récord.

Aparte del Centro de Mando: solo lee los archivos que esa página publica (de ahí salen también las cuotas de TriunfoBet).
No entra a TriunfoBet, no usa tu cuenta y no apuesta: sus condiciones prohíben el software automático.

Uso: python avisador.py ver | prueba | informe | marcador ID [mandar]      (el ciclo continuo lo lleva vigia.py)
Variable: BOT_CANAL (canal privado de ntfy).
"""
import json
import os
import re
import sys
import uuid
from datetime import timedelta

import bot as B
import finales as F
from tb import destino, mercados, nombres, origen, tiempo, validador
from tb.red import DatosMalos, Lector, SinConexion

AQUI = os.path.dirname(os.path.abspath(__file__))
ESTADO = os.path.join(AQUI, "datos", "tb.json")
INFORME = os.path.join(AQUI, "TRIUNFOBET.md")
CENTRO = "https://raw.githubusercontent.com/AndresJCC33/centro-mando-web/main"
CFG = {"origen.modo": "datos", "origen.categorias": ["dale", "oro", "pick"], "origen.respaldo_pagina": False,
       "validacion.max_antiguedad_min": 25, "validacion.parecido_minimo": 0.74, "validacion.ventaja_minima": 0.08,
       "validacion.tolerancia_hora_min": 60, "validacion.minutos_antes": 5, "validacion.caida_cuota_max": 0.1,
       "validacion.subida_cuota_max": 0.3, "validacion.valor_minimo": 0.03}
VALOR_MAX = 0.15
CUOTA = (1.4, 4.0)
POR_DIA = 6                  # apuestas tuyas por día
PERDIDA_DIA = 3.0            # unidades: con esto perdido hoy, no hay más avisos hasta mañana
SILENCIO = (23, 7)           # no suena de 11 pm a 7 am; a las 7 sale solo lo que siga valiendo
META = 100
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def pct(x):
    return f"{x * 100:+.1f} %".replace(".", ",")


def baja_clave(r, juegos):
    if r.mercado not in ("ml", "hcp", "dnb") or r.lado not in ("l", "v"):
        return None
    for g in juegos:
        b = g.get("bajas_graves") or {}
        if g.get("id") == r.juego:
            return "; ".join(b.get(r.lado) or []) or None
    return None


class Avisador:
    def __init__(self, avisos, base=CENTRO, reloj=tiempo.ahora, ruta=None, lector=None):
        self.av, self.reloj, self.ruta = avisos, reloj, ruta or ESTADO
        self.lector = lector or Lector(base)
        self.d = json.load(open(self.ruta, encoding="utf-8")) if os.path.exists(self.ruta) else {}
        for k, v in (("picks", {}), ("pausa", None), ("vistos", []), ("leido", 0), ("juegos", {}), ("fin", {}), ("susp", {})):
            self.d.setdefault(k, v)
        self.vio = {}
        self.enlaces, self.cat, self.hist, self.mira, self.abrir = {}, {}, {}, {}, F.bajar

    def base(self, url):
        """Fija la versión exacta de los datos (para no leer una copia vieja)."""
        self.lector.base = url

    def guardar(self):
        os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
        with open(self.ruta + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.d, f, ensure_ascii=False, indent=0, sort_keys=True)
        os.replace(self.ruta + ".tmp", self.ruta)

    # ---- tus apuestas
    def puestas(self, dia=None):
        return [x for x in self.d["picks"].values() if x["estado"] in ("puesta", "terminada") and (not dia or tiempo.dia(tiempo.leer(x["puesta"])) == dia)]

    def freno(self):
        hoy = tiempo.dia(self.reloj())
        if self.d["pausa"]:
            return "en pausa"
        if len(self.puestas(hoy)) >= POR_DIA:
            return f"ya van {POR_DIA} apuestas hoy"
        perdido = -sum(x["u"] for x in self.puestas(hoy) if x["estado"] == "terminada")
        if perdido >= PERDIDA_DIA:
            return f"hoy van {perdido:.1f} unidades perdidas"
        return None

    # ---- validador
    def validar(self, r, cartelera, juegos, vivo):
        """Devuelve (veredicto, motivo). motivo None = pasa todo."""
        ahora = self.reloj()
        v = validador.validar(r, cartelera, CFG, ahora)
        if not v.ok:
            return v, v.motivo
        if v.valor > VALOR_MAX:
            return v, f"valor de {pct(v.valor)}: casi siempre es un dato malo"
        if not CUOTA[0] <= v.cuota <= CUOTA[1]:
            return v, f"cuota {v.cuota:.2f} fuera de rango"
        if vivo and vivo.get("tipo") != "viento" and vivo.get("casa") != "TriunfoBet" and (vivo.get("tb") or {}).get("conf") is not True:
            return v, "sin confirmar con un precio reciente de Pinnacle"
        if vivo and vivo.get("tipo") == "precio" and not vivo.get("testigo"):   # 25-dic (auditoría): Pinnacle solo no basta
            return v, "falta la doble lectura con otro precio"
        b = baja_clave(r, juegos)
        if b:
            return v, f"baja clave: {b}"
        return v, None

    def leer(self):
        L = origen.leer_datos(self.lector, CFG["origen.categorias"])
        doc = self.lector.json("datos/pick_dale.json")
        return L, destino.leer(self.lector), (self.lector.json("datos/juegos_analisis.json", obligatorio=False) or {}).get("juegos") or [], doc

    # ---- mensajes
    def texto(self, x, cuota=None):
        h = tiempo.leer(x["inicio"])
        hora = f"{DIAS[h.weekday()]} {h.day}" + ("" if x.get("sin_hora") else f", {h.hour % 12 or 12}:{h:%M} {'am' if h.hour < 12 else 'pm'}")
        c = cuota or x["cuota"]
        return f"{x['local']} 🏠 vs {x['visita']} · {hora}\n🎯 {x['apuesta']}\n💵 {c:.2f} ({B.americana(c)})"

    def avisar(self, x, que="VALIDADO"):
        v = (tiempo.leer(x["inicio"]) + timedelta(hours=1)).timestamp()
        t = self.texto(x) + f"\n⛔ Si al abrir paga menos de {x['minima']:.2f} ({B.americana(x['minima'])}), no la pongas\n💰 1 unidad · valor {pct(x['valor'])}"
        if x.get("tipo") == "viento":
            t += "\n🌬 Pick por viento: lo respalda la historia" + (f". Contra Pinnacle hoy: {pct(x['cuota'] * x['pc'] - 1)}" if x.get("pc") else ", no Pinnacle")
        else:
            w = x.get("testigo")
            t += f"\n✔ Pinnacle y {w['quien']} de acuerdo en dos lecturas · con {w['quien']}: {pct(w['ev'])}" if w else "\n✔ Validado: cuota, línea y bajas"
        return self.av.enviar(f"{'🟡' if x['cat'] == 'oro' else '🟢'} {que} · {origen.NOMBRE_CAT[x['cat']]} · {x['liga'].split(' · ')[-1]}", t,
                              [self.av.boton("La puse", "si", x["id"], v), self.av.boton("No la puse", "no", x["id"], v),
                               self.av.boton("Pausar", "pausar", "tb", self.reloj().timestamp() + 11 * 3600)], prioridad=5 if x["cat"] == "oro" else 4, abrir=x["url"])

    def atender(self):
        """Lo que tocaste en los avisos."""
        ahora, cambio = self.reloj(), False
        for m in self.av.respuestas(self.d["leido"] or ahora.timestamp() - 3600):
            if m.get("id") in self.d["vistos"]:
                continue
            self.d["vistos"] = (self.d["vistos"] + [m.get("id")])[-200:]
            self.d["leido"] = max(self.d["leido"], int(m.get("time") or 0))
            cambio = True
            f = self.av.leer_ficha(m.get("message"), ahora)
            if not f:
                continue
            accion, cosa = f
            if accion in ("si", "no"):
                x = next((x for x in self.d["picks"].values() if x["id"] == cosa), None)
                if x and x["estado"] in ("avisado", "caido", "descartada", "puesta"):   # se puede corregir antes de calificar
                    antes, x["estado"] = x["estado"], "puesta" if accion == "si" else "descartada"
                    if antes == x["estado"]:      # tocaste dos veces: ya estaba
                        continue
                    x["puesta"] = tiempo.iso(tiempo.leer(ahora)) if accion == "si" else None
                    if accion == "si":
                        self.av.enviar("📝 Anotada", self.texto(x) + "\nSi fue sin querer, toca «No la puse» en el aviso.", prioridad=3)
                    elif antes == "puesta":
                        self.av.enviar("🗑 Quitada de tus apuestas", self.texto(x), prioridad=3)
            elif accion == "pausar" and not self.d["pausa"]:
                self.d["pausa"] = uuid.uuid4().hex[:8]
                self.av.enviar("⏸ Avisos en pausa", "No llegan más picks hasta que los reanudes.", [self.av.boton("Reanudar", "reanudar", self.d["pausa"], ahora.timestamp() + 30 * 86400)], prioridad=3)
            elif accion == "reanudar" and cosa == self.d["pausa"]:
                self.d["pausa"] = None
                self.av.enviar("▶️ Avisos encendidos", "Vuelven a llegar los picks validados.", prioridad=3)
            elif accion == "quitar":
                self.d["juegos"] = {i: g for i, g in self.d["juegos"].items() if g.get("k") != cosa}
            elif accion == "prueba":
                self.av.enviar("✅ Los botones funcionan", "Así se anotan tus apuestas.", prioridad=3)
        if cambio:
            self.guardar()
        return cambio

    # ---- juegos marcados con la campana y resultado al terminar
    def pedidos(self, lista, dueno):
        """Los pedidos de la campana llegan como issues del repositorio (la página abre uno ya escrito y Andrés toca «Create»: ntfy no
        acepta envíos desde páginas web). Solo valen los suyos y de un juego publicado. Devuelve los números que hay que cerrar."""
        ahora, listos = self.reloj(), []
        for x in lista or []:
            m = re.search(r"^juego: (.+)$", str(x.get("body") or ""), re.M)
            if (x.get("user") or {}).get("login") != dueno or not str(x.get("title")).startswith("Avisar: ") or not m or "pull_request" in x:
                continue
            i, g = m[1].strip(), self.cat.get(m[1].strip())
            if not self.cat:
                break            # todavía no se han leído los juegos: en la próxima
            if g and i not in self.d["juegos"] and len(self.d["juegos"]) < 60:
                q = dict({k: g[k] for k in ("deporte", "liga", "local", "visita", "inicio")}, k=uuid.uuid4().hex[:10])
                h = tiempo.leer(q["inicio"])
                a, b = (F.corto(q["deporte"], q[k]) for k in ("local", "visita"))
                if not self.av.enviar("🔔 Te aviso al terminar", f"{a} 🏠 – {b} · {DIAS[h.weekday()]} {h.day}, {h.hour % 12 or 12}:{h:%M} {'am' if h.hour < 12 else 'pm'}",
                                      [self.av.boton("Quitar", "quitar", q["k"], (h + timedelta(hours=6)).timestamp())], prioridad=3, abrir=F.pagina_juego()):
                    continue
                self.d["juegos"][i] = q
            listos.append(x["number"])
        if listos:
            self.guardar()
        return listos

    def pendientes(self, ahora):
        """{id: (juego, marcado, [picks tuyos], [picks del Centro])} de lo que ya empezó y falta avisar."""
        out = {}
        def pon(i, g):
            if not i or i in self.d["fin"] or not g.get("inicio") or g.get("sin_hora"):
                return None
            t = tiempo.minutos(tiempo.leer(g["inicio"]), ahora)
            return out.setdefault(i, (g, i in self.d["juegos"], [], [])) if 0 <= t <= 8 * 60 else None
        for i, g in self.d["juegos"].items():
            pon(i, g)
        for x in self.d["picks"].values():
            if "u" not in x and x["estado"] in ("puesta", "avisado", "sin respuesta"):
                o = pon(x["juego"], x)
                if o:
                    o[2].append(x)
        for h in self.hist.values():
            if (h.get("cat") in ("oro", "dale", "pick", "verde") and h.get("tipo") != "jugador" and h.get("estado") in ("vivo", "jugado") and h.get("resultado") == "PENDIENTE"
                    and (h.get("casa") == "TriunfoBet" or h.get("en_tb"))):
                o = pon(h.get("juego"), h)
                if o and not any(F.espanol(x["apuesta"]) == F.espanol(h["apuesta"]) for x in [*o[2], *o[3]]):
                    o[3].append(h)
        return out

    def finales(self):
        """Mira los juegos en curso que importan y avisa el que acaba de terminar. True si hay algo que guardar."""
        ahora, cambio = self.reloj(), False
        for i, (g, marcado, mios, otros) in self.pendientes(ahora).items():
            e, m = self.enlaces.get(i), self.mira.setdefault(i, {"t": 0, "o": None})
            if not e or ahora.timestamp() - m["t"] < (170 if i in self.d["susp"] and (m["o"] or {}).get("fase") == "suspendido" else 12 if (m["o"] or {}).get("fase") in ("cerca", "final", "suspendido") else 55):
                continue
            m["t"], antes = ahora.timestamp(), m["o"]
            try:
                o = m["o"] = F.leer(e, self.abrir)
            except Exception as x:  # noqa: BLE001  una lectura mala no frena a las demás
                print("marcador:", type(x).__name__)
                continue
            if o["fase"] not in ("final", "suspendido") or o != antes:       # dos lecturas iguales
                continue
            if o["fase"] == "suspendido" and i in self.d["susp"]:            # ya se dijo: puede seguir otro rato, y entonces sí llega el final
                continue
            if self.avisar_final(i, g, marcado, mios, otros, o, ahora):
                cambio = True
        if cambio:
            self.guardar()
        return cambio

    def marcador(self, g, o):
        """El marcador final en imagen, con los logos: (nombre, bytes). None si no se pudo hacer: el aviso sale igual."""
        if o["fase"] != "final":
            return None
        try:
            import tarjeta
            L, C = (self.lector.json(f"datos/{n}.json", obligatorio=False) or {} for n in ("logos", "colores"))
            b = tarjeta.dibujar(g, o, tuple(F.corto(g["deporte"], g[k]) for k in ("local", "visita")), L.get("equipos"), C)
            return tarjeta.nombre(b), b
        except Exception as e:  # noqa: BLE001
            print("sin imagen:", type(e).__name__, str(e)[:120])
            return None

    def avisar_final(self, i, g, marcado, mios, otros, o, ahora):
        ps, toca, cuenta = [], marcado, ""
        if o["fase"] == "suspendido":
            ps, toca = [(x["apuesta"], "ANULADA", None) for x in mios if x["estado"] == "puesta"], marcado or any(x["estado"] == "puesta" for x in mios)
        else:
            for x in mios:
                r = F.se_dio(x["m"], x["lado"], x["linea"], x["deporte"], o)
                if r:
                    u = round(x["cuota"] - 1, 3) if r == "GANADA" else -1.0 if r == "PERDIDA" else 0.0
                    ps.append((x["apuesta"], r, u if x["estado"] == "puesta" else None, x))
            for h in otros:
                k = h.get("meta") or {}
                r = F.se_dio(k.get("m"), k.get("lado"), k.get("linea"), h["deporte"], o)
                if r:
                    ps.append((h["apuesta"], r, None, None))
            tuyas = [(p[2], p[3]) for p in ps if p[2] is not None]
            toca = toca or bool(tuyas)
            if tuyas:
                T = [y["u"] for y in self.puestas() if y["estado"] == "terminada"] + [u for u, _ in tuyas]
                cuenta = f"\nVas {sum(T):+.2f} u en {len(T)} apuesta{"s" * (len(T) > 1)}".replace(".", ",").replace("-", "−")
        if not ps and not marcado:
            self.d["susp" if o["fase"] == "suspendido" else "fin"][i] = tiempo.iso(ahora)
            return True
        callado = ahora.hour >= SILENCIO[0] or ahora.hour < SILENCIO[1]
        t, x = F.mensaje(g, o, [p[:3] for p in ps], cuenta)
        if not self.av.enviar(t, x, prioridad=2 if callado and not toca else 4 if toca else 3, abrir=F.pagina_juego(), imagen=self.marcador(g, o)):
            return False        # no salió: se reintenta en la próxima lectura
        if o["fase"] == "suspendido":
            self.d["susp"][i] = tiempo.iso(ahora)
            return True
        for p in ps:
            y = p[3]
            if y:
                y.update(resultado=p[1], marcador=f"{o['l']}-{o['v']}", u=p[2] if p[2] is not None else round(y["cuota"] - 1, 3) if p[1] == "GANADA" else -1.0 if p[1] == "PERDIDA" else 0.0)
                if y["estado"] == "puesta":
                    y["estado"] = "terminada"
        self.d["fin"][i] = tiempo.iso(ahora)
        self.d["juegos"].pop(i, None)
        print("final avisado:", i)
        return True

    # ---- una vuelta
    def vuelta(self):
        ahora, antes = self.reloj(), json.dumps(self.d, sort_keys=True)
        L, cart, juegos, doc = self.leer()
        self.cat, self.hist = {g["id"]: g for g in juegos if g.get("id")}, doc.get("hist") or {}
        self.enlaces = (self.lector.json("datos/vivo_enlaces.json", obligatorio=False) or {}).get("juegos") or self.enlaces
        crudos = {h.get("id"): h for h in doc.get("ahora") or []}
        vivas = {}
        hora_callada = ahora.hour >= SILENCIO[0] or ahora.hour < SILENCIO[1]
        for r in L.picks:
            crudo = crudos.get(r.ref)
            v, motivo = self.validar(r, cart, juegos, crudo)
            k = r.huella
            vivas[k] = (r, v, motivo)
            x = self.d["picks"].get(k)
            if not motivo and not x:
                otro = next((y for y in self.d["picks"].values() if y["juego"] == r.juego and y["estado"] in ("avisado", "puesta")), None)
                motivo = "ya hay una apuesta de ese partido" if otro else self.freno() or ("hora de silencio" if hora_callada else None)
            if motivo:
                if self.vio.get(k) != motivo:
                    print(f"no sale: {r.apuesta} ({r.liga}): {motivo}")
                    self.vio[k] = motivo
                continue
            if x:
                if x["estado"] == "avisado":
                    x["ahora"] = v.cuota
                elif x["estado"] == "caido" and x["tipo"] == "viento" and not hora_callada and not self.freno():   # el pronóstico volvió al rango
                    y = dict(x, cuota=v.cuota, valor=v.valor, estado="avisado", t=tiempo.iso(ahora))
                    y.pop("motivo", None)
                    if self.avisar(y, "VOLVIÓ"):
                        x.pop("motivo", None)
                        x.update(y)
                continue
            x = dict(id=uuid.uuid4().hex[:10], juego=r.juego, ref=r.ref, cat=r.cat, tipo=(crudo or {}).get("tipo") or "precio", deporte=r.deporte, liga=r.liga, local=r.local, visita=r.visita,
                     inicio=r.inicio, sin_hora=r.sin_hora, m=r.mercado, lado=r.lado, linea=r.linea, apuesta=r.apuesta, cuota=v.cuota, p=r.p, valor=v.valor,
                     minima=round(1.03 / r.p + 0.004999, 2), url=v.evento.url, estado="avisado", t=tiempo.iso(ahora), puesta=None)
            c = ((doc.get("hist") or {}).get(r.ref) or {}).get("cierre") or {}
            if c.get("p") and x["tipo"] == "viento":   # en los de precio solo vale el que salga después (cierres)
                x["pc"] = c["p"]
            if (crudo or {}).get("testigo"):
                x["testigo"] = crudo["testigo"]
            if self.avisar(x):
                self.d["picks"][k] = x
                print(f"avisado: {x['apuesta']} a {x['cuota']:.2f}")
        self.caidas(vivas, cart, ahora)
        self.cierres(doc)
        self.calificar(ahora)
        lim = ahora - timedelta(days=200)
        self.d["picks"] = {k: x for k, x in self.d["picks"].items() if tiempo.leer(x["t"]) > lim}
        for c in ("fin", "susp"):
            self.d[c] = {k: t for k, t in self.d[c].items() if tiempo.leer(t) > ahora - timedelta(days=2)}
        self.d["juegos"] = {k: g for k, g in self.d["juegos"].items() if tiempo.leer(g["inicio"]) > ahora - timedelta(hours=12)}
        if json.dumps(self.d, sort_keys=True) != antes:
            self.guardar()
            with open(INFORME if self.ruta == ESTADO else self.ruta + ".md", "w", encoding="utf-8") as f:
                f.write(self.informe())
            return True
        return False

    def caidas(self, vivas, cart, ahora):
        """Un pick avisado que dejó de valer antes de que lo pusieras: se avisa una vez."""
        if not cart.generado or tiempo.minutos(cart.generado, ahora) > CFG["validacion.max_antiguedad_min"]:
            return           # sin cuotas frescas no se sabe: no se da por caído
        for k, x in self.d["picks"].items():
            if x["estado"] != "avisado":
                continue
            if tiempo.minutos(ahora, tiempo.leer(x["inicio"])) < 5:
                x["estado"] = "sin respuesta"
                continue
            r, v, motivo = vivas.get(k, (None, None, "dejó de cumplir las reglas"))
            if motivo:
                x["estado"], x["motivo"] = "caido", motivo
                if tiempo.minutos(tiempo.leer(x["t"]), ahora) <= 120:
                    self.av.enviar("🔴 Ya no la tomes", self.texto(x, v.cuota if v else None) + f"\n💡 {motivo}\nSi ya la pusiste, mantenla y toca «La puse» en el aviso.", prioridad=3)

    def cierres(self, doc):
        """El último precio justo de Pinnacle antes del juego, para saber si la cuota que tomaste valía."""
        H = doc.get("hist") or {}
        for x in self.d["picks"].values():
            c = (H.get(x["ref"]) or {}).get("cierre") or {}
            if c.get("t") and x["tipo"] != "viento" and tiempo.leer(c["t"]) <= tiempo.leer(x["t"]):
                continue             # el mismo precio con que salió: no comprueba nada
            if c.get("p") and x.get("pc") != c["p"]:
                x["pc"] = c["p"]

    def calificar(self, ahora):
        pend = [x for x in self.d["picks"].values() if "u" not in x and ahora > tiempo.leer(x["inicio"]) + timedelta(hours=1, minutes=45)]
        if not pend:
            return
        rs = [r for r in (self.lector.json("datos/resultados.json", obligatorio=False) or {}).values() if isinstance(r, dict) and r.get("gl") is not None]
        for x in pend:
            c = []
            for r in rs:
                if r.get("deporte") != x["deporte"] or abs(tiempo.minutos(tiempo.leer(r["inicio"]), tiempo.leer(x["inicio"]))) > (900 if x.get("sin_hora") else 120):
                    continue
                s, _, inv = nombres.puntaje(x["local"], x["visita"], r["local"], r["visita"])
                if s >= 0.74:
                    c.append((s, r, inv))
            c.sort(key=lambda t: -t[0])
            if not c or (len(c) > 1 and c[0][0] - c[1][0] < 0.08):
                continue
            r, inv = c[0][1], c[0][2]
            gl, gv = (r["gv"], r["gl"]) if inv else (r["gl"], r["gv"])
            pro = x["deporte"] == "Fútbol" and any(z in str(r.get("detalle") or "").upper() for z in ("AET", "PEN", "ET"))
            q = mercados.calificar(x["m"], x["lado"], x["linea"], gl, gv, pro)
            x.update(resultado=q, marcador=f"{gl}-{gv}", u=round(x["cuota"] - 1, 3) if q == "GANADA" else -1.0 if q == "PERDIDA" else 0.0)
            if x["estado"] == "puesta":
                x["estado"] = "terminada"
                T = [y for y in self.puestas() if y["estado"] == "terminada"]
                self.av.enviar(("🟢 Ganada" if x["u"] > 0 else "🔴 Perdida" if x["u"] < 0 else "⚪ Devuelta") + f" {x['u']:+.2f} u".replace(".", ","),
                               f"{x['apuesta']} · {x['local']} 🏠 {gl} – {gv} {x['visita']}\nVas {sum(y['u'] for y in T):+.2f} u en {len(T)} apuestas".replace("+-", "-"), prioridad=3)

    def informe(self):
        def fila(n, xs):
            t = [x for x in xs if "u" in x]
            c = [x["cuota"] * x["pc"] - 1 for x in xs if x.get("pc") and "u" in x and x.get("tipo") != "viento"]
            return f"| {n} | {len(xs)} | {sum(x['u'] > 0 for x in t)}-{sum(x['u'] < 0 for x in t)} | {sum(x['u'] for x in t):+.2f} | {pct(sum(c) / len(c)) + f' ({len(c)})' if c else '—'} |".replace(".", ",")
        P = list(self.d["picks"].values())
        n = len([x for x in self.puestas() if x["estado"] == "terminada"])
        return "\n".join(["# Avisos de TriunfoBet", "", f"Actualizado: {self.reloj():%d-%m-%Y %H:%M} (Caracas){' · EN PAUSA' if self.d['pausa'] else ''}", "",
                          "| Grupo | Picks | Récord | Unidades | Valor contra el cierre |", "|---|---|---|---|---|", fila("Las que pusiste", self.puestas()), fila("Todos los avisados", P), "",
                          f"Apuestas tuyas terminadas: {n} de {META} para sacar conclusiones. Una unidad es el monto que tú decidas, siempre el mismo.", ""])


def armar():
    canal = (os.environ.get("BOT_CANAL") or "").strip()
    if not canal:
        raise ValueError("falta el secreto BOT_CANAL")
    return Avisador(B.Avisos(canal, "tb|" + canal))


if __name__ == "__main__":
    a = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if a == "ver":            # qué saldría ahora, sin mandar nada
            class Mudo(B.Avisos):
                def enviar(self, t, x, b=(), prioridad=4, abrir=None, imagen=None):
                    print(f"\n{t}\n{x}\n[{' | '.join(z['label'] for z in b)}] → {abrir}")
                    return True
                def respuestas(self, d): return []
            X = Avisador(Mudo("ver", "ver"), ruta="/tmp/tb_ver.json")
            X.vuelta()
        elif a == "prueba":
            x = armar()
            print("enviado:", x.av.enviar("🟢 Prueba de avisos", "Toca «Probar»: así vas a anotar tus apuestas.\nTocar el aviso abre TriunfoBet.", [x.av.boton("Probar", "prueba", "x", x.reloj().timestamp() + 11 * 3600)], abrir="https://triunfobet.com"))
        elif a == "marcador":     # el aviso final de un juego ya jugado: marcador ID (lo muestra) · marcador ID mandar (lo manda)
            import base64
            x = Avisador(B.Avisos("", "ver"), ruta="/tmp/tb_ver.json") if sys.argv[3:] != ["mandar"] else armar()
            H = x.lector.json("datos/analisis_historial.json")["juegos"]
            g = next((j for j in H if j["id"] == sys.argv[2]), {})
            e = (x.lector.json("datos/vivo_enlaces.json", obligatorio=False) or {}).get("juegos", {}).get(sys.argv[2])
            o = F.leer(e) if e else dict(fase="final", l=g["res"][0], v=g["res"][1], pro=False, l90=None, v90=None) if g.get("res") else {}
            if o.get("fase") != "final":
                raise ValueError("ese juego no tiene marcador final")
            im, (t, y) = x.marcador(g, o), F.mensaje(g, o, [])
            print(t, "|", y, "|", im and (im[0], len(im[1])))
            if sys.argv[3:] == ["mandar"]:
                print("enviado:", x.av.enviar(t, y, prioridad=3, abrir=F.pagina_juego(), imagen=im))
            elif im:
                b = base64.b64encode(im[1]).decode()
                print("\n".join("CRU " + b[i:i + 3000] for i in range(0, len(b), 3000)))
        elif a == "informe":
            print(armar().informe())
        else:
            print(__doc__)
    except (ValueError, SinConexion, DatosMalos) as e:
        print("No se pudo:", e)
        sys.exit(1)
