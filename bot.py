"""Bot de Cloudbet: pick → validador → tu aprobación → apuesta. Proyecto aparte del Centro de Mando (solo lee lo que publica).

Modos (ajustes.json):
  simulado  → no manda ninguna orden: anota lo que habría apostado. Puede correr en GitHub.
  ficticio  → manda órdenes con el dinero de prueba de Cloudbet (PLAY_EUR).
  real      → dinero de verdad. Pide además la variable BOT_REAL=SI, y tu aprobación en cada una de las primeras 100.

Uso: python bot.py una-vez | servir | estado | pausar | reanudar | aviso-prueba
Variables: CLOUDBET_KEY (obligatoria), BOT_CANAL (canal privado de ntfy para avisos), BOT_REAL (solo en modo real).
"""
import collections
import fcntl
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

import medidor as M

AQUI = os.path.dirname(os.path.abspath(__file__))
ESTADO = os.path.join(AQUI, "datos", "bot.json")
AJUSTES = os.path.join(AQUI, "ajustes.json")
API = "https://sports-api.cloudbet.com"
NTFY = "https://ntfy.sh"
CCS = M.CCS
APROBADAS_MINIMAS = 100        # apuestas reales con aprobación obligatoria; no se cambia desde ajustes.json
VIVAS = ("enviando", "desconocida", "pendiente", "aceptada", "simulada")     # dinero en juego (o que podría estarlo)
TOPES = {"monto": (0.1, 25), "minutos_para_aprobar": (1, 60), "valor_minimo": (0.01, 0.15), "valor_maximo": (0.03, 0.15), "cuota_minima": (1.1, 10),
         "cuota_maxima": (1.2, 10), "pinnacle_max_min": (1, 40), "minutos_antes": (2, 600), "horas_antes": (1, 72), "apuestas_por_dia": (0, 50),
         "perdida_dia": (0, 100), "caida_maxima": (0, 300)}


class Dudosa(Exception):
    """No se sabe si la orden entró: jamás se repite, solo se pregunta por ella."""


class Rechazo(Exception):
    pass


def cargar_ajustes(ruta=None, entorno=None):
    a = json.load(open(ruta or AJUSTES, encoding="utf-8"))
    entorno = os.environ if entorno is None else entorno
    if a.get("modo") not in ("simulado", "ficticio", "real"):
        raise ValueError("modo desconocido en ajustes.json")
    for k, (lo, hi) in TOPES.items():
        v = a.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise ValueError(f"ajustes.json: «{k}» debe estar entre {lo} y {hi}")
    if a["modo"] == "real" and entorno.get("BOT_REAL") != "SI":
        raise ValueError("para dinero real hace falta la variable BOT_REAL=SI")
    a["moneda"] = {"simulado": "", "ficticio": "PLAY_EUR", "real": a.get("moneda_real")}[a["modo"]]
    if a["modo"] == "real" and (not a["moneda"] or a["moneda"] == "PLAY_EUR"):
        raise ValueError("ajustes.json: falta moneda_real")
    return a


class Cloudbet:
    """Conexión oficial. La clave solo viaja en la cabecera y nunca sale en un mensaje de error."""

    def __init__(self, clave, publica=False):
        self.clave, self.publica = clave, publica

    def _pedir(self, ruta, cuerpo=None):
        h = {"accept": "application/json", "Content-Type": "application/json", "X-API-Key": self.clave, "User-Agent": "bot/1.0"}
        req = urllib.request.Request(API + ruta, headers=h, data=None if cuerpo is None else json.dumps(cuerpo).encode())
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if cuerpo is not None and e.code in (400, 401, 403, 404, 422, 429):   # no la procesó: seguro que no entró
                raise Rechazo(f"HTTP {e.code}") from None
            if cuerpo is not None:
                raise Dudosa(f"HTTP {e.code}") from None
            raise RuntimeError(f"Cloudbet respondió HTTP {e.code} en {ruta.split('?')[0]}") from None
        except (OSError, ValueError) as e:
            if cuerpo is not None:
                raise Dudosa(type(e).__name__) from None
            raise RuntimeError(f"Cloudbet no respondió ({type(e).__name__})") from None

    def deporte(self, k):
        return self._pedir(f"/pub/v2/odds/sports/{k}")

    def competencia(self, k, mercados):
        if self.publica:      # solo en simulado: para apostar de verdad se usan las cuotas que la conexión deja apostar
            return M.cuotas_publicas(k, mercados)
        return self._pedir(f"/pub/v2/odds/competitions/{urllib.parse.quote(k)}?" + urllib.parse.urlencode([("markets", m) for m in mercados]))

    def evento(self, i):
        return self._pedir(f"/pub/v2/odds/events/{int(i)}")

    def saldo(self, moneda):
        return float(self._pedir(f"/pub/v1/account/currencies/{urllib.parse.quote(moneda)}/balance")["amount"])

    def apostar(self, ref, moneda, monto, evento, mercado_url, cuota):
        return self._pedir("/pub/v4/bets/place/straight", {
            "referenceId": ref, "currency": moneda, "stake": f"{monto:g}", "acceptPartialStake": False,
            "priceChange": {"value": "BETTER"},      # si la cuota baja, la apuesta no entra
            "selection": {"eventId": str(evento), "marketUrl": mercado_url, "price": f"{cuota:g}"}})

    def buscar(self, op):
        q = {"betIds": op["bet_id"]} if op.get("bet_id") else {"referenceIds": op["ref"]}
        r = self._pedir("/pub/v4/bets?" + urllib.parse.urlencode(q))
        if not isinstance(r, dict) or not isinstance(r.get("bets"), list):
            raise RuntimeError("respuesta de apuestas con otro formato")
        return next((b for b in r["bets"] if b.get("referenceId") == op["ref"] or (op.get("bet_id") and b.get("betId") == op["bet_id"])), None)


class Avisos:
    """Avisos por ntfy. Las respuestas van a otro canal y firmadas: sin la firma no se acepta ninguna."""

    def __init__(self, canal, clave):
        self.canal = (canal or "").strip()
        self.llave = hashlib.sha256(b"firma-bot|" + clave.encode()).digest()
        self.vuelta = f"{self.canal}-r{self._f('canal')[:12]}" if self.canal else ""

    def _f(self, t):
        return hmac.new(self.llave, t.encode(), hashlib.sha256).hexdigest()

    def ficha(self, accion, cosa, vence):
        t = f"{accion}.{cosa}.{int(vence)}"
        return f"{t}.{self._f(t)[:24]}"

    def leer_ficha(self, txt, ahora):
        p = str(txt).strip().split(".")
        if len(p) != 4 or not hmac.compare_digest(self._f(".".join(p[:3]))[:24], p[3]) or not p[2].isdigit() or int(p[2]) < ahora.timestamp():
            return None
        return p[0], p[1]

    def boton(self, nombre, accion, cosa, vence):
        return {"action": "http", "label": nombre, "url": f"{NTFY}/{self.vuelta}", "method": "POST", "body": self.ficha(accion, cosa, vence), "clear": True}

    def _con_imagen(self, titulo, texto, prioridad, abrir, imagen):
        """El aviso con una imagen (nombre, bytes): ntfy la guarda 3 horas y el teléfono la baja al recibirlo."""
        q = {"title": titulo, "message": texto, "priority": prioridad, "filename": imagen[0], **({"click": abrir} if abrir else {})}
        req = urllib.request.Request(f"{NTFY}/{self.canal}?{urllib.parse.urlencode(q)}", data=imagen[1], method="PUT",
                                     headers={"Content-Type": "image/png" if imagen[0].endswith("png") else "image/jpeg"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300

    def enviar(self, titulo, texto, botones=(), prioridad=4, abrir=None, imagen=None):
        if not self.canal:
            return False
        if imagen and not botones:
            try:
                if self._con_imagen(titulo, texto, prioridad, abrir, imagen):
                    return True
            except (OSError, ValueError) as e:      # ntfy no aceptó la imagen: sale el aviso de siempre
                print("imagen no enviada:", type(e).__name__, getattr(e, "code", ""))
        d = {"topic": self.canal, "title": titulo, "message": texto, "priority": prioridad, "actions": list(botones)}
        if abrir:
            d["click"] = abrir
        try:
            req = urllib.request.Request(NTFY + "/", data=json.dumps(d).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=15) as r:
                return 200 <= r.status < 300
        except (OSError, ValueError) as e:
            print("aviso no enviado:", type(e).__name__)
            return False

    def respuestas(self, desde):
        if not self.canal:
            return []
        try:
            with urllib.request.urlopen(f"{NTFY}/{self.vuelta}/json?poll=1&since={int(desde)}", timeout=20) as r:
                return [m for m in (json.loads(x) for x in r.read().decode("utf-8").splitlines() if x.strip()) if m.get("event") == "message"]
        except (OSError, ValueError) as e:
            print("no pude leer respuestas:", type(e).__name__)
            return []


def americana(c):
    return f"+{round((c - 1) * 100)}" if c >= 2 else f"-{round(100 / (c - 1))}"


def texto_apuesta(o):
    eq = {"l": o["local"], "v": o["visita"], "e": "Empate"}
    if o["m"] == "ml":
        return "Empate" if o["lado"] == "e" else f"Gana {eq[o['lado']]}"
    if o["m"] == "hcp":
        return f"{eq[o['lado']]} {o['linea'] if o['lado'] == 'l' else -o['linea']:+g}"
    return f"{'Más' if o['lado'] == 'o' else 'Menos'} de {o['linea']:g}"


def calificar(o, gl, gv):
    """'ganada', 'perdida' o 'nula' con el marcador (local, visita)."""
    if o["m"] == "ml":
        if gl == gv and not o.get("tres"):
            return "nula"
        return "ganada" if o["lado"] == ("l" if gl > gv else "v" if gv > gl else "e") else "perdida"
    if o["m"] == "hcp":
        d = gl + o["linea"] - gv
        d = d if o["lado"] == "l" else -d
    else:
        d = gl + gv - o["linea"]
        d = d if o["lado"] == "o" else -d
    return "ganada" if d > 0 else "perdida" if d < 0 else "nula"


class Bot:
    def __init__(self, aj, casa, avisos, bajar=M.bajar, reloj=lambda: datetime.now(timezone.utc), ruta=None):
        self.aj, self.casa, self.av, self.bajar, self.reloj, self.ruta = aj, casa, avisos, bajar, reloj, ruta or ESTADO
        self.d = json.load(open(self.ruta, encoding="utf-8")) if os.path.exists(self.ruta) else {}
        self.d.setdefault("ops", [])
        self.d.setdefault("freno", None)
        self.d.setdefault("leido", 0)
        self.d.setdefault("vistos", [])
        for o in self.d["ops"]:
            if o["estado"] == "enviando":       # se apagó a mitad de una orden: hay que preguntar, no repetir
                o["estado"] = "desconocida"

    # ---- memoria
    def guardar(self):
        os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
        with open(self.ruta + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.d, f, ensure_ascii=False, indent=0)
            f.flush()
            os.fsync(f.fileno())
        os.replace(self.ruta + ".tmp", self.ruta)

    def mias(self):
        return [o for o in self.d["ops"] if o["modo"] == self.aj["modo"]]

    def dia(self, t=None):
        return (M.hora(t) if t else self.reloj()).astimezone(CCS).date().isoformat()

    def poner_freno(self, motivo, hasta=None):
        if self.d["freno"] and not self.d["freno"].get("hasta"):
            return
        self.d["freno"] = {"motivo": motivo, "hasta": hasta, "t": self.reloj().isoformat(), "id": uuid.uuid4().hex[:8]}
        self.guardar()
        self.av.enviar("⛔ Bot detenido", motivo + ("\nSigue mañana." if hasta else "\nNo apuesta hasta que lo reanudes."), [] if hasta else self.botones_freno())

    def botones_freno(self):
        v = self.reloj().timestamp() + 11 * 3600
        return [self.av.boton("Reanudar", "reanudar", self.d["freno"]["id"], v)] if self.d["freno"] else [self.av.boton("Apagar bot", "apagar", "bot", v)]

    # ---- cuentas
    def ganancia(self, o):
        """Lo que dejó una apuesta terminada. Si Cloudbet no dice cuánto devolvió, se cuenta como perdida (lo prudente)."""
        if o["estado"] != "terminada":
            return 0.0
        return round((o.get("devuelto") or 0.0) - o["monto"], 6)

    def riesgo_hoy(self):
        """Lo peor que puede pasar hoy: lo ya perdido más todo lo que está en juego de hoy."""
        h = [o for o in self.mias() if o.get("puesta") and self.dia(o["puesta"]) == self.dia()]
        return sum(o["monto"] for o in h if o["estado"] in VIVAS) - sum(self.ganancia(o) for o in h)

    def caida(self):
        s = m = 0.0
        for o in sorted((o for o in self.mias() if o["estado"] == "terminada"), key=lambda o: o.get("cerrada") or ""):
            s += self.ganancia(o)
            m = max(m, s)
        return m - s

    def revisar_frenos(self):
        f = self.d["freno"]
        if f and f.get("hasta") and self.dia() >= f["hasta"]:
            self.d["freno"] = f = None
        if f:
            return
        desde = self.d.get("base_frenos") or ""
        if self.aj["caida_maxima"] and self.caida() - self.d.get("caida_vista", 0) >= self.aj["caida_maxima"]:
            return self.poner_freno(f"La caída desde el mejor momento llegó a {self.caida():.2f}.")
        ult = [o for o in self.mias() if o.get("enviada") and o["enviada"] > desde][-20:]
        if sum(o["estado"] == "rechazada" for o in ult) >= 10:
            return self.poner_freno("Cloudbet rechazó 10 de las últimas 20 órdenes.")

    # ---- validador
    def validar(self, o, ev, p, juegos, ahora):
        """Todas las comprobaciones, con el dato de este momento. Devuelve [(qué, pasa, detalle)] y actualiza la cuota."""
        a, L = self.aj, []
        dep = o["dep_cb"]
        ini = M.hora(o["ini"])
        edad = (ahora - M.hora(p["act"])).total_seconds() / 60 if p and p.get("act") else 1e9
        L.append(("precio de Pinnacle reciente", 0 <= edad <= a["pinnacle_max_min"] + (15 if o["estado"] == "esperando" else 0), f"{edad:.0f} min" if edad < 1e6 else "sin precio"))
        r = M.partido_cb(p, [ev]) if p and ev else None
        L.append(("mismo partido y sin empezar", bool(r) and str(ev.get("id")) == str(o["evento"]), ev.get("status") if ev else "no está"))
        igual = None
        if r:
            igual = next((x for x in M.comparar(p, ev, r[1], M.MERCADOS[dep]) if (x["m"], x["lado"], x["linea"]) == (o["m"], o["lado"], o["linea"])), None)
        L.append(("misma apuesta y línea", bool(igual), "" if igual else "Cloudbet o Pinnacle cambió la línea"))
        if igual:
            v = igual["cuota"] * igual["p"] - 1
            o.update(cuota=igual["cuota"], p=igual["p"], valor=round(v, 4), minima=round((1 + a["valor_minimo"]) / igual["p"], 3))
            L.append(("valor", a["valor_minimo"] <= v <= a["valor_maximo"], f"{v:+.1%}"))
            L.append(("cuota en el rango de tus reglas", a["cuota_minima"] <= igual["cuota"] <= a["cuota_maxima"], f"{igual['cuota']:.2f}"))
            L.append(("Cloudbet acepta el monto", igual.get("max") is None or float(igual["max"]) >= o["monto"], f"máximo {igual.get('max')}"))
        falta = (ini - ahora).total_seconds() / 60
        L.append(("tiempo antes del juego", a["minutos_antes"] <= falta <= a["horas_antes"] * 60, f"{falta:.0f} min"))
        L.append(("deporte permitido", o["dep"] not in a["deportes_fuera"], o["dep"]))
        baja = self.baja_clave(o, juegos)
        L.append(("sin baja clave en ese equipo", not baja, baja or ""))
        otras = [x for x in self.mias() if x is not o and x["partido"] == o["partido"] and x["estado"] in VIVAS + ("esperando", "terminada")]
        L.append(("una sola apuesta por partido", not otras, ""))
        hoy = [x for x in self.mias() if x is not o and x.get("puesta") and self.dia(x["puesta"]) == self.dia()]
        L.append(("tope de apuestas del día", len([x for x in hoy if x["estado"] != "rechazada"]) < a["apuestas_por_dia"], f"{len(hoy)} de {a['apuestas_por_dia']}"))
        L.append(("tope de pérdida del día", self.riesgo_hoy() + o["monto"] <= a["perdida_dia"] + 1e-9, f"{self.riesgo_hoy():.2f} en riesgo"))
        L.append(("bot encendido", not self.d["freno"], (self.d["freno"] or {}).get("motivo", "")))
        return L

    @staticmethod
    def baja_clave(o, juegos):
        """Baja grave del equipo que se apoya, según el análisis del Centro de Mando: la cuota puede no haberla descontado."""
        if o["m"] not in ("ml", "hcp") or o["lado"] not in ("l", "v"):
            return None
        for g in juegos:
            b = g.get("bajas_graves") or {}
            if not (b.get("l") or b.get("v")):
                continue
            try:
                if abs((M.hora(g["inicio"]) - M.hora(o["ini"])).total_seconds()) > 5400:
                    continue
            except (KeyError, ValueError):
                continue
            s, _, inv = M.puntaje(o["local"], o["visita"], g.get("local"), g.get("visita"))
            if s >= 0.8:
                lado = o["lado"] if not inv else {"l": "v", "v": "l"}[o["lado"]]
                return "; ".join(b.get(lado) or []) or None
        return None

    # ---- órdenes
    def colocar(self, o, ahora):
        o["puesta"] = ahora.isoformat()
        if self.aj["modo"] == "simulado":
            o["estado"] = "simulada"
            self.guardar()
            self.av.enviar("🧪 Simulada", self.resumen(o), prioridad=3)
            return
        try:
            saldo = self.casa.saldo(self.aj["moneda"])
        except (RuntimeError, KeyError, TypeError, ValueError) as e:
            o.update(estado="cancelada", nota=f"no pude leer el saldo ({e})", puesta=None)
            return self.guardar()
        if saldo < o["monto"]:
            o.update(estado="cancelada", nota=f"saldo insuficiente ({saldo:g} {self.aj['moneda']})", puesta=None)
            self.guardar()
            self.av.enviar("Sin saldo", o["nota"])
            return
        o.update(estado="enviando", ref=str(uuid.uuid4()), enviada=ahora.isoformat())
        self.guardar()                    # primero queda escrito y después se manda: si algo falla, no se repite
        try:
            r = self.casa.apostar(o["ref"], self.aj["moneda"], o["monto"], o["evento"], o["url"], o["cuota"])
            self.aplicar(o, r)
        except Rechazo as e:
            o.update(estado="rechazada", nota=str(e))
        except Exception as e:  # noqa: BLE001  cualquier otra cosa: pudo haber entrado
            o.update(estado="desconocida", nota=f"sin respuesta clara ({type(e).__name__})")
        self.guardar()
        t = {"aceptada": "✅ Apuesta puesta", "pendiente": "⏳ Apuesta enviada", "rechazada": "❌ Cloudbet no la aceptó", "desconocida": "⚠️ Sin confirmar"}.get(o["estado"], "Apuesta")
        self.av.enviar(t, self.resumen(o) + (f"\n{o['nota']}" if o.get("nota") else ""), prioridad=3)

    def aplicar(self, o, r):
        s = str((r or {}).get("state") or "").upper()
        if r and r.get("betId"):
            o["bet_id"] = r["betId"]
        if s == "ACCEPTED":
            o["estado"] = "aceptada"
        elif s == "PENDING_ACCEPTANCE":
            o["estado"] = "pendiente"
        elif s == "REJECTED":
            o.update(estado="rechazada", nota=str(r.get("rejectionCode") or "sin motivo"))
        elif s in ("COMPLETED", "CANCELLED"):
            dev = next((r[k] for k in ("returnAmount", "return", "payout") if r.get(k) not in (None, "")), None)
            if s == "CANCELLED" and dev is None:
                dev = o["monto"]
            try:
                o["devuelto"] = float(dev)
            except (TypeError, ValueError):
                o["devuelto"], o["nota"] = None, "Cloudbet no dijo cuánto devolvió: se cuenta como perdida; revísala en la app"
            o.update(estado="terminada", cerrada=self.reloj().isoformat())
        else:
            raise Dudosa("estado desconocido")
        if o["estado"] != "terminada" and r.get("price"):
            try:
                o["cuota_real"] = float(r["price"])
            except (TypeError, ValueError):
                pass

    def seguir_ordenes(self, ahora):
        for o in self.mias():
            if o["estado"] not in ("desconocida", "pendiente", "aceptada"):
                continue
            if o["estado"] == "aceptada" and ahora < M.hora(o["ini"]) + timedelta(hours=1, minutes=30):
                continue
            try:
                r = self.casa.buscar(o)
            except RuntimeError as e:
                print("no pude consultar una apuesta:", e)
                continue
            antes = o["estado"]
            if r is None:
                # no aparece: solo después de 30 minutos se da por no recibida (nunca se reenvía)
                if antes == "desconocida" and ahora - M.hora(o["enviada"]) > timedelta(minutes=30):
                    o.update(estado="no-entro", nota="Cloudbet no la recibió")
            else:
                try:
                    self.aplicar(o, r)
                except Dudosa:
                    continue
            if o["estado"] != antes:
                self.guardar()
                if o["estado"] == "terminada":
                    g = self.ganancia(o)
                    self.av.enviar(("🟢" if g > 0 else "⚪" if g == 0 else "🔴") + f" {g:+.2f}", self.resumen(o) + (f"\n{o['nota']}" if o.get("nota") and o.get("devuelto") is None else ""), prioridad=3)

    def calificar_simuladas(self, ahora):
        pend = [o for o in self.mias() if o["estado"] == "simulada" and ahora > M.hora(o["ini"]) + timedelta(hours=2)]
        if not pend:
            return
        rs = [r for r in self.bajar(M.CENTRO + "resultados.json").values() if isinstance(r, dict) and r.get("gl") is not None]
        for o in pend:
            c = []
            for r in rs:
                if r.get("deporte") != o["dep"] or abs((M.hora(r["inicio"]) - M.hora(o["ini"])).total_seconds()) > 5400:
                    continue
                s, _, inv = M.puntaje(o["local"], o["visita"], r["local"], r["visita"])
                if s >= 0.8:
                    c.append((s, r, inv))
            c.sort(key=lambda x: -x[0])
            if len(c) > 1 and c[0][0] - c[1][0] < 0.08:
                continue
            if not c:
                if ahora > M.hora(o["ini"]) + timedelta(days=4):
                    o.update(estado="terminada", devuelto=o["monto"], cerrada=ahora.isoformat(), nota="sin marcador: no cuenta")
                continue
            r, inv = c[0][1], c[0][2]
            if o["dep"] == "Fútbol" and any(x in str(r.get("detalle") or "").upper() for x in ("AET", "ET", "PEN")):
                o.update(estado="terminada", devuelto=o["monto"], cerrada=ahora.isoformat(), nota="hubo prórroga: no se sabe el marcador a los 90")
                continue
            gl, gv = (r["gv"], r["gl"]) if inv else (r["gl"], r["gv"])
            q = calificar(o, gl, gv)
            o.update(estado="terminada", marcador=f"{gl}-{gv}", cerrada=ahora.isoformat(), devuelto=round(o["monto"] * o["cuota"], 4) if q == "ganada" else o["monto"] if q == "nula" else 0.0)

    # ---- avisos y respuestas
    def resumen(self, o):
        h = M.hora(o["ini"]).astimezone(CCS)
        c = o.get("cuota_real") or o["cuota"]
        return "\n".join([f"{o['visita']} @ {o['local']} · {h:%d/%m} {h.hour % 12 or 12}:{h:%M} {'am' if h.hour < 12 else 'pm'}", f"🎯 {texto_apuesta(o)}",
                          f"💵 {c:.2f} ({americana(c)}) · monto {o['monto']:g} {self.aj['moneda']}".rstrip(), f"📈 Valor {o['valor']:+.1%} · mínima {o['minima']:.2f}"])

    def pide_aprobacion(self):
        if self.aj["modo"] == "real":
            hechas = sum(1 for o in self.mias() if o["estado"] in ("aceptada", "terminada") and o.get("aprobada"))
            return self.aj["aprobacion"] or hechas < APROBADAS_MINIMAS
        return self.aj["modo"] == "ficticio" and self.aj["aprobacion"]

    def proponer(self, o, ahora):
        vence = min(ahora + timedelta(minutes=self.aj["minutos_para_aprobar"]), M.hora(o["ini"]) - timedelta(minutes=self.aj["minutos_antes"]))
        o.update(estado="esperando", vence=vence.isoformat())
        self.guardar()
        v = vence.timestamp()
        n = max(1, round((vence - ahora).total_seconds() / 60))
        ok = self.av.enviar("🟢 ¿Apuesto?" if self.aj["modo"] == "real" else "🟢 ¿Apuesto? (ficticio)", self.resumen(o) + f"\n✔ Validado · tienes {n} min",
                            [self.av.boton("Aprobar", "si", o["id"], v), self.av.boton("No", "no", o["id"], v), self.av.boton("Apagar bot", "apagar", "bot", ahora.timestamp() + 11 * 3600)], prioridad=5)
        if not ok:
            o.update(estado="cancelada", nota="no pude mandarte el aviso")

    def atender(self, ahora):
        """Lee lo que tocaste en los avisos. Devuelve las apuestas aprobadas."""
        apro = []
        for m in self.av.respuestas(self.d["leido"] or ahora.timestamp() - 3600):
            if m.get("id") in self.d["vistos"]:
                continue
            self.d["vistos"] = (self.d["vistos"] + [m.get("id")])[-300:]
            self.d["leido"] = max(self.d["leido"], int(m.get("time") or 0))
            f = self.av.leer_ficha(m.get("message"), ahora)
            if not f:
                continue
            accion, cosa = f
            if accion == "apagar":
                self.poner_freno("Lo apagaste tú.")
            elif accion == "reanudar" and self.d["freno"] and self.d["freno"]["id"] == cosa:
                self.reanudar()
            elif accion in ("si", "no"):
                o = next((x for x in self.mias() if x["id"] == cosa and x["estado"] == "esperando"), None)
                if o and accion == "no":
                    o["estado"] = "descartada"
                elif o and ahora <= M.hora(o["vence"]):
                    o["aprobada"] = ahora.isoformat()
                    apro.append(o)
        for o in self.mias():
            if o["estado"] == "esperando" and not o.get("aprobada") and ahora > M.hora(o["vence"]):
                o["estado"] = "vencida"
        self.guardar()
        return apro

    def reanudar(self):
        self.d.update(freno=None, base_frenos=self.reloj().isoformat(), caida_vista=self.caida())
        self.guardar()
        self.av.enviar("▶️ Bot encendido", "Vuelve a revisar picks.", self.botones_freno(), prioridad=3)

    # ---- una vuelta completa
    def aprobadas(self, ahora, lista):
        """Lo que aprobaste se valida OTRA VEZ con los datos de este momento antes de mandarlo."""
        if not lista:
            return
        pr = self.bajar(M.CENTRO + "precios.json")
        juegos = self.juegos()
        por_id = {p["id"]: dict(p, act=p.get("act") or pr["generado"]) for l in pr["ligas"] for p in l["partidos"]}
        for o in lista:
            try:
                L = self.validar(o, self.casa.evento(o["evento"]), por_id.get(o["partido"]), juegos, ahora)
            except RuntimeError as e:
                L = [("Cloudbet responde", False, str(e))]
            mal = [f"{q}: {d}".rstrip(": ") for q, ok, d in L if not ok]
            if mal:
                o.update(estado="cancelada", nota="; ".join(mal))
                self.guardar()
                self.av.enviar("No la puse", self.resumen(o) + "\n" + "\n".join(f"✖ {x}" for x in mal), prioridad=3)
            else:
                self.colocar(o, ahora)

    def juegos(self):
        return self.bajar(M.CENTRO + "juegos_analisis.json").get("juegos") or []

    def vuelta(self):
        ahora = self.reloj()
        self.aprobadas(ahora, self.atender(ahora))
        if self.aj["modo"] != "simulado":
            self.seguir_ordenes(ahora)
        else:
            self.calificar_simuladas(ahora)
        self.revisar_frenos()
        self.guardar()
        if self.d["freno"]:
            print("detenido:", self.d["freno"]["motivo"])
            return
        pr = self.bajar(M.CENTRO + "precios.json")
        nuevas, cuenta = self.buscar_picks(pr, ahora)
        for o in nuevas:
            if self.d["freno"]:
                break
            L = self.validar(o, o.pop("_ev"), o.pop("_p"), self._juegos, ahora)
            mal = [q for q, ok, _ in L if not ok]
            if mal:
                cuenta[f"no pasa: {mal[0]}"] += 1
                continue
            self.d["ops"].append(o)
            cuenta["picks"] += 1
            if self.pide_aprobacion():
                self.proponer(o, ahora)
            else:
                self.colocar(o, ahora)
        self.podar(ahora)
        self.guardar()
        print(dict(cuenta) or "sin partidos con precio reciente")

    def buscar_picks(self, pr, ahora):
        """Cuotas de Cloudbet que pagan más que el precio justo de Pinnacle, con las mismas reglas de tus picks."""
        a, out, c = self.aj, [], collections.Counter()
        deportes, eventos = {}, {}
        ya = {(o["partido"], o["m"], o["lado"]) for o in self.mias()}
        for l in pr.get("ligas") or []:
            dep = M.deporte_de(l["clave"])
            if not dep or l["deporte"] in a["deportes_fuera"]:
                continue
            for p in l.get("partidos") or []:
                p = dict(p, act=p.get("act") or pr["generado"])
                falta = (M.hora(p["inicio"]) - ahora).total_seconds() / 60
                if not a["minutos_antes"] <= falta <= a["horas_antes"] * 60 or (ahora - M.hora(p["act"])).total_seconds() / 60 > a["pinnacle_max_min"]:
                    continue
                c["partidos"] += 1
                if dep not in deportes:
                    deportes[dep] = self.casa.deporte(dep)
                if l["clave"] not in eventos:
                    eventos[l["clave"]] = [e for k in M.competencias(deportes[dep], l["clave"]) for e in (self.casa.competencia(k, list(M.MERCADOS[dep].values())).get("events") or [])]
                r = M.partido_cb(p, eventos[l["clave"]])
                if not r:
                    continue
                c["en Cloudbet"] += 1
                mejores = [x for x in M.comparar(p, r[0], r[1], M.MERCADOS[dep]) if a["valor_minimo"] <= x["cuota"] * x["p"] - 1 <= a["valor_maximo"]
                           and a["cuota_minima"] <= x["cuota"] <= a["cuota_maxima"] and (p["id"], x["m"], x["lado"]) not in ya]
                if not mejores:
                    continue
                x = max(mejores, key=lambda x: x["cuota"] * x["p"])
                out.append(dict(id=uuid.uuid4().hex[:10], modo=a["modo"], estado="nueva", t=ahora.isoformat(), partido=p["id"], evento=r[0]["id"], dep=l["deporte"], dep_cb=dep,
                                liga=l["nombre"], ini=p["inicio"], local=p["local"], visita=p["visita"], m=x["m"], lado=x["lado"], linea=x["linea"],
                                tres=any(z["clave"] == "Draw" for z in p.get("lados") or []), url=x["url"], cuota=x["cuota"], p=x["p"], monto=float(a["monto"]), _ev=r[0], _p=p))
        out.sort(key=lambda o: -(o["cuota"] * o["p"]))
        self._juegos = self.juegos() if out else []
        return out, c

    def podar(self, ahora):
        lim = ahora - timedelta(days=180)
        self.d["ops"] = [o for o in self.d["ops"] if o["estado"] in VIVAS or M.hora(o["t"]) > lim]

    def estado(self):
        T = [o for o in self.mias() if o["estado"] == "terminada"]
        g = sum(self.ganancia(o) for o in T)
        gan, per = sum(self.ganancia(o) > 0 for o in T), sum(self.ganancia(o) < 0 for o in T)
        t = [f"Modo {self.aj['modo']} · {'detenido: ' + self.d['freno']['motivo'] if self.d['freno'] else 'encendido'}", f"Récord {gan}-{per} · {g:+.2f}",
             f"Abiertas {sum(o['estado'] in VIVAS for o in self.mias())} · riesgo de hoy {self.riesgo_hoy():.2f} de {self.aj['perdida_dia']:g}"]
        if self.aj["modo"] != "simulado":
            try:
                t.append(f"Saldo {self.casa.saldo(self.aj['moneda']):g} {self.aj['moneda']}")
            except (RuntimeError, KeyError, TypeError, ValueError) as e:
                t.append(f"Saldo: no pude leerlo ({e})")
        return "\n".join(t)


def armar():
    clave = (os.environ.get("CLOUDBET_KEY") or "").strip()
    if not clave:
        raise M.SinClave("falta CLOUDBET_KEY")
    aj = cargar_ajustes()
    av = Avisos(os.environ.get("BOT_CANAL"), clave)
    if aj["modo"] == "real" and not av.canal:
        raise ValueError("en modo real hace falta BOT_CANAL: sin avisos no puedes aprobar ni apagar")
    return Bot(aj, Cloudbet(clave, aj["modo"] == "simulado"), av)


def servir(b):
    b.av.enviar("▶️ Bot encendido", b.estado(), b.botones_freno(), prioridad=3)
    prox = 0
    while True:
        try:
            if time.time() >= prox:
                prox = time.time() + 300
                b.vuelta()
            else:
                ahora = b.reloj()
                b.aprobadas(ahora, b.atender(ahora))
        except (RuntimeError, OSError, KeyError, TypeError, ValueError) as e:
            print(datetime.now(CCS).isoformat(timespec="seconds"), "vuelta con error:", type(e).__name__, e)
        time.sleep(10 if any(o["estado"] == "esperando" for o in b.mias()) else 45)


def main(orden):
    os.makedirs(os.path.dirname(ESTADO), exist_ok=True)
    cerrojo = open(ESTADO + ".cerrojo", "w")
    try:
        fcntl.flock(cerrojo, fcntl.LOCK_EX | fcntl.LOCK_NB)      # nunca dos bots a la vez
    except OSError:
        if orden != "estado":
            raise ValueError("el bot ya está corriendo; usa los botones de los avisos") from None
    b = armar()
    if orden == "una-vez":
        b.vuelta()
    elif orden == "servir":
        servir(b)
    elif orden == "estado":
        print(b.estado())
        b.av.enviar("Estado del bot", b.estado(), b.botones_freno(), prioridad=3)
    elif orden == "pausar":
        b.poner_freno("Lo apagaste tú.")
    elif orden == "reanudar":
        b.reanudar()
    elif orden == "aviso-prueba":
        print("enviado:", b.av.enviar("Prueba del bot", "Toca un botón: así se aprueba una apuesta.", [b.av.boton("Aprobar", "prueba", "x", time.time() + 600)]))
    else:
        print(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) > 1 else "")
    except (M.SinClave, RuntimeError, ValueError) as e:
        print("No se pudo:", e)
        sys.exit(1)
