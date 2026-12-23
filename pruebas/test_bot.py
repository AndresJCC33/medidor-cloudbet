import json, os, re, sys, urllib.parse
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pytest
import bot as B
import medidor as M
from test_medidor import AHORA, DOC_FUT, INI, evento, mk, partido, precios, sel

FUT = {"soccer.match_odds": mk("period=ft", sel("home", 4.4), sel("draw", 3.6), sel("away", 2.12)),
       "soccer.total_goals": mk("period=ft", sel("over", 1.8, "total=2.5"), sel("under", 2.0, "total=2.5"))}


class Casa:
    def __init__(self):
        self.ordenes, self.bancos, self.modo, self.ev, self.plata = [], {}, "ACCEPTED", dict(evento("Wolves", "Man United", FUT), id=77), 100.0

    def deporte(self, k): return DOC_FUT
    def competencia(self, k, m): return {"events": [self.ev]}
    def evento(self, i): return self.ev
    def saldo(self, m):
        if self.plata is None: raise RuntimeError("no responde")
        return self.plata

    def apostar(self, ref, moneda, monto, ev, url, cuota):
        self.ordenes.append(dict(ref=ref, moneda=moneda, monto=monto, ev=ev, url=url, cuota=cuota))
        r = dict(referenceId=ref, betId="b" + ref[:4], state=self.modo, price=str(cuota))
        if self.modo == "corte-entro": self.bancos[ref] = dict(r, state="ACCEPTED"); raise B.Dudosa("timeout")
        if self.modo == "corte-no": raise B.Dudosa("timeout")
        if self.modo == "http400": raise B.Rechazo("HTTP 400")
        if self.modo == "raro": r["state"] = "ALGO_NUEVO"
        if self.modo == "REJECTED": r["rejectionCode"] = "PRICE_ABOVE_MARKET"
        self.bancos[ref] = r
        return r

    def buscar(self, op): return self.bancos.get(op["ref"])


class Av(B.Avisos):
    def __init__(self): super().__init__("canal", "CLAVE"); self.env, self.buzon, self.anda = [], [], True
    def enviar(self, t, x, botones=(), prioridad=4): self.env.append((t, x, list(botones))); return self.anda
    def respuestas(self, desde): return self.buzon
    def tocar(self, nombre, ahora, i=-1):
        b = next(b for b in [e for e in self.env if any(z["label"] == nombre for z in e[2])][i][2] if b["label"] == nombre)
        self.buzon.append(dict(id=str(len(self.buzon)), time=int(ahora.timestamp()), event="message", message=b["body"]))


class Mundo:
    def __init__(self, tmp, modo="ficticio", **aj):
        a = json.load(open(B.AJUSTES)); a.update(modo=modo, **aj)
        (tmp / "a.json").write_text(json.dumps(a))
        self.aj = B.cargar_ajustes(str(tmp / "a.json"), {"BOT_REAL": "SI"})
        self.t, self.tmp, self.casa, self.av, self.p, self.juegos, self.res = AHORA, tmp, Casa(), Av(), partido(), [], {}
        self.nuevo()

    def nuevo(self): self.b = B.Bot(self.aj, self.casa, self.av, self.bajar, lambda: self.t, str(self.tmp / "d" / "bot.json")); return self.b
    def bajar(self, u):
        if u.endswith("precios.json"): return precios(self.p, gen=M.hora(self.p["act"]))
        if u.endswith("juegos_analisis.json"): return {"juegos": self.juegos}
        if u.endswith("resultados.json"): return self.res
        raise AssertionError(u)
    def op(self): return self.b.d["ops"][-1]


@pytest.fixture
def m(tmp_path): return Mundo(tmp_path)


def test_de_punta_a_punta(m):
    m.b.vuelta()
    o = m.op()
    assert o["estado"] == "esperando" and not m.casa.ordenes            # nada sale sin aprobar
    assert (o["m"], o["lado"], o["cuota"]) == ("ml", "v", 2.12)          # 4,40 queda fuera del rango 1,70–4,00
    assert "Gana Manchester United" in m.av.env[-1][1] and "mínima 2.06" in m.av.env[-1][1]
    m.av.tocar("Aprobar", m.t); m.t += timedelta(minutes=2); m.b.vuelta()
    assert m.casa.ordenes == [dict(ref=o["ref"], moneda="PLAY_EUR", monto=1.0, ev=77, url="soccer.match_odds/away", cuota=2.12)]
    assert o["estado"] == "aceptada"
    m.b.vuelta(); m.b.vuelta()
    assert len(m.casa.ordenes) == 1                                       # el mismo toque no apuesta dos veces
    m.casa.bancos[o["ref"]].update(state="COMPLETED", returnAmount="2.12"); m.t = INI + timedelta(hours=3); m.b.vuelta()
    assert o["estado"] == "terminada" and round(m.b.ganancia(o), 2) == 1.12 and "1-0 · +1.12" in m.b.estado()


@pytest.mark.parametrize("cambio,motivo", [
    (lambda m: m.casa.ev["markets"]["soccer.match_odds"]["submarkets"]["period=ft"]["selections"][2].update(price=2.0), "valor"),
    (lambda m: m.casa.ev.update(status="TRADING_LIVE"), "mismo partido"),
    (lambda m: m.casa.ev.update(home={"name": "Leeds United"}), "mismo partido"),
    (lambda m: m.casa.ev["markets"].pop("soccer.match_odds"), "misma apuesta"),
    (lambda m: m.p["lados"][2].update(p=.46), "valor"),
    (lambda m: m.p.update(act=(AHORA - timedelta(hours=2)).isoformat()), "Pinnacle reciente"),
    (lambda m: m.juegos.append(dict(inicio=m.p["inicio"], local="Wolverhampton", visita="Man United", bajas_graves={"l": [], "v": ["Bruno Fernandes: fuera"]})), "Bruno Fernandes"),
    (lambda m: m.casa.ev["markets"]["soccer.match_odds"]["submarkets"]["period=ft"]["selections"][2].update(maxStake=.5), "acepta el monto")])
def test_se_valida_otra_vez_al_aprobar(tmp_path, cambio, motivo):
    import copy
    m = Mundo(tmp_path); m.casa.ev = copy.deepcopy(m.casa.ev)
    m.b.vuelta(); m.av.tocar("Aprobar", m.t); cambio(m); m.t += timedelta(minutes=1)
    m.b.aprobadas(m.t, m.b.atender(m.t))
    assert not m.casa.ordenes and m.op()["estado"] == "cancelada" and motivo in m.av.env[-1][1]


def test_tarde_no_vale(m):
    m.b.vuelta(); m.av.tocar("Aprobar", m.t); m.t += timedelta(minutes=11); m.b.vuelta()
    assert not m.casa.ordenes and m.b.d["ops"][0]["estado"] == "vencida"


def test_decir_que_no(m):
    m.b.vuelta(); m.av.tocar("No", m.t); m.b.vuelta(); m.b.vuelta()
    assert not m.casa.ordenes and [o["estado"] for o in m.b.d["ops"]] == ["descartada"]


def test_respuestas_falsas(m):
    m.b.vuelta(); o = m.op(); bien = m.av.ficha("si", o["id"], (m.t + timedelta(minutes=5)).timestamp())
    otra = B.Avisos("canal", "OTRA").ficha("si", o["id"], (m.t + timedelta(minutes=5)).timestamp())
    for i, x in enumerate(["si", f"si.{o['id']}.9999999999.abc", otra, bien[:-1] + ("0" if bien[-1] != "0" else "1"), None, "a.b.c.d.e", bien.replace("si.", "no.")]):
        m.av.buzon.append(dict(id=f"f{i}", time=int(m.t.timestamp()), event="message", message=x))
    m.b.vuelta()
    assert not m.casa.ordenes and o["estado"] == "esperando"


def aprobar(m): m.b.vuelta(); m.av.tocar("Aprobar", m.t); m.b.aprobadas(m.t, m.b.atender(m.t)); return m.op()


def test_corte_de_red_nunca_repite(m):
    m.casa.modo = "corte-entro"; o = aprobar(m)
    assert o["estado"] == "desconocida" and o["estado"] in B.VIVAS
    m.b.vuelta(); assert o["estado"] == "aceptada" and len(m.casa.ordenes) == 1


def test_corte_y_no_entro(m):
    m.casa.modo = "corte-no"; o = aprobar(m); m.b.vuelta(); assert o["estado"] == "desconocida"
    m.t += timedelta(minutes=31); m.b.vuelta(); assert o["estado"] == "no-entro" and len(m.casa.ordenes) == 1


def test_estado_que_no_conocemos(m):
    m.casa.modo = "raro"; o = aprobar(m); assert o["estado"] == "desconocida" and len(m.casa.ordenes) == 1


def test_se_apaga_a_mitad_de_la_orden(m):
    m.b.vuelta(); m.op().update(estado="enviando", ref="r1", enviada=m.t.isoformat(), puesta=m.t.isoformat()); m.b.guardar()
    m.casa.bancos["r1"] = dict(referenceId="r1", state="ACCEPTED", betId="x"); m.nuevo(); m.b.vuelta()
    assert m.op()["estado"] == "aceptada" and not m.casa.ordenes


def test_queda_escrito_antes_de_mandar(m):
    ver = []
    orig = m.casa.apostar
    m.casa.apostar = lambda ref, *a: (ver.append([o["estado"] for o in json.load(open(m.b.ruta))["ops"] if o.get("ref") == ref]), orig(ref, *a))[1]
    aprobar(m); assert ver == [["enviando"]]


@pytest.mark.parametrize("plata,nota", [(None, "saldo"), (.5, "insuficiente")])
def test_sin_saldo(m, plata, nota):
    m.casa.plata = plata; o = aprobar(m); assert o["estado"] == "cancelada" and nota in o["nota"] and not m.casa.ordenes


def muchas(m, n, **k):
    for i in range(n):
        m.b.d["ops"].append(dict(dict(id=f"z{i}", modo=m.aj["modo"], estado="aceptada", t=m.t.isoformat(), puesta=m.t.isoformat(), enviada=m.t.isoformat(), partido=f"q{i}", ini=(m.t + timedelta(hours=9)).isoformat(),
                                    m="ml", lado="l", linea=None, monto=1.0, cuota=2.0, p=.5, dep="NBA", local="A", visita="B", minima=2.0, valor=.03), **k))


def test_perdida_maxima_del_dia(m):
    muchas(m, 5); m.b.vuelta(); assert len(m.b.d["ops"]) == 5 and not m.casa.ordenes          # 5 en juego = 5 de riesgo
    m.b.d["ops"][0].update(estado="terminada", devuelto=2.0, cerrada=m.t.isoformat()); m.b.vuelta()
    assert len(m.b.d["ops"]) == 6                                                             # ganó una: vuelve a haber margen


def test_tope_de_cantidad(tmp_path):
    m = Mundo(tmp_path, perdida_dia=50); muchas(m, 8); m.b.vuelta(); assert len(m.b.d["ops"]) == 8


def test_caida_maxima_y_reanudar(m):
    muchas(m, 10, estado="terminada", devuelto=0.0, puesta=(AHORA - timedelta(days=2)).isoformat(), cerrada=(AHORA - timedelta(days=1)).isoformat())
    m.b.vuelta(); assert "caída" in m.b.d["freno"]["motivo"] and len(m.b.d["ops"]) == 10
    m.t += timedelta(days=0, minutes=1); m.b.vuelta(); assert len(m.b.d["ops"]) == 10
    m.av.tocar("Reanudar", m.t); m.b.vuelta(); assert not m.b.d["freno"] and len(m.b.d["ops"]) == 11


def test_boton_de_apagar(m):
    m.b.vuelta(); m.av.tocar("Aprobar", m.t); m.av.tocar("Apagar bot", m.t); m.b.vuelta()
    assert not m.casa.ordenes and m.b.d["freno"]                          # apagar gana aunque se haya aprobado
    m.nuevo(); m.b.vuelta(); assert m.b.d["freno"] and not m.casa.ordenes  # sigue apagado al reiniciar


def test_muchos_rechazos(m):
    muchas(m, 10, estado="rechazada", puesta=(AHORA - timedelta(days=1)).isoformat()); m.b.vuelta()
    assert "rechazó" in m.b.d["freno"]["motivo"]


def test_no_dice_cuanto_devolvio(m):
    o = aprobar(m); m.casa.bancos[o["ref"]].update(state="COMPLETED"); m.t = INI + timedelta(hours=3); m.b.vuelta()
    assert o["estado"] == "terminada" and m.b.ganancia(o) == -1.0 and "revísala" in m.av.env[-1][1]


def test_real_con_candados(tmp_path):
    a = json.load(open(B.AJUSTES)); a["modo"] = "real"; f = tmp_path / "x.json"; f.write_text(json.dumps(a))
    with pytest.raises(ValueError): B.cargar_ajustes(str(f), {})
    m = Mundo(tmp_path, "real", aprobacion=False)
    assert m.b.pide_aprobacion()                                         # aunque se apague en los ajustes
    muchas(m, 100, estado="terminada", devuelto=1.0, aprobada="x", puesta=(AHORA - timedelta(days=3)).isoformat(), cerrada=AHORA.isoformat())
    assert not m.b.pide_aprobacion()
    m2 = Mundo(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, "real"); aprobar(m2); assert m2.casa.ordenes[0]["moneda"] == "USDT"


def test_sin_aviso_no_hay_apuesta(m):
    m.av.anda = False; m.b.vuelta(); assert m.op()["estado"] == "cancelada" and not m.casa.ordenes


def test_simulado_no_toca_la_cuenta(tmp_path):
    m = Mundo(tmp_path, "simulado")
    def no(*a): raise AssertionError("no debe llamarse")
    m.casa.apostar = m.casa.saldo = m.casa.buscar = no
    m.b.vuelta(); o = m.op(); assert o["estado"] == "simulada"
    m.res = {"1": dict(deporte="Fútbol", inicio=m.p["inicio"], local="Wolverhampton Wanderers", visita="Manchester United", gl=0, gv=2, detalle="Final")}
    m.t = INI + timedelta(hours=3); m.b.vuelta(); assert o["marcador"] == "0-2" and round(m.b.ganancia(o), 2) == 1.12


def test_ajustes_fuera_de_rango(tmp_path):
    for k, v in (("monto", 500), ("perdida_dia", -1), ("valor_minimo", 0), ("monto", "1"), ("modo", "otro"), ("monto", True)):
        a = json.load(open(B.AJUSTES)); a[k] = v; f = tmp_path / "x.json"; f.write_text(json.dumps(a))
        with pytest.raises(ValueError): B.cargar_ajustes(str(f), {})


def test_calificar():
    c = lambda m, l, ln, gl, gv, t=False: B.calificar(dict(m=m, lado=l, linea=ln, tres=t), gl, gv)
    assert [c("ml", "l", None, 2, 1), c("ml", "e", None, 1, 1, True), c("ml", "l", None, 1, 1, True), c("ml", "l", None, 1, 1)] == ["ganada", "ganada", "perdida", "nula"]
    assert [c("hcp", "l", -2.0, 10, 8), c("hcp", "v", -2.5, 10, 8), c("hcp", "l", 3.5, 8, 11)] == ["nula", "ganada", "ganada"]
    assert [c("tot", "o", 2.5, 2, 1), c("tot", "u", 3.0, 2, 1)] == ["ganada", "nula"]


def test_orden_oficial_y_clave_oculta(monkeypatch):
    vio = {}
    class R:
        status = 200
        def __enter__(s): return s
        def __exit__(s, *a): return False
        def read(s): return b'{"state":"ACCEPTED"}'
    def abrir(req, timeout=0): vio.update(url=req.full_url, h=dict(req.headers), d=json.loads(req.data)); return R()
    monkeypatch.setattr(B.urllib.request, "urlopen", abrir)
    B.Cloudbet("SECRETO").apostar("r", "PLAY_EUR", 1.0, 77, "soccer.total_goals/over?total=2.5", 1.95)
    assert vio["url"] == "https://sports-api.cloudbet.com/pub/v4/bets/place/straight" and vio["h"]["X-api-key"] == "SECRETO"
    assert vio["d"] == {"referenceId": "r", "currency": "PLAY_EUR", "stake": "1", "acceptPartialStake": False, "priceChange": {"value": "BETTER"},
                        "selection": {"eventId": "77", "marketUrl": "soccer.total_goals/over?total=2.5", "price": "1.95"}}
    import io, urllib.error
    for cod, ex in ((400, B.Rechazo), (403, B.Rechazo), (500, B.Dudosa), (504, B.Dudosa)):
        def falla(req, timeout=0, c=cod): raise urllib.error.HTTPError(req.full_url, c, "SECRETO", {}, io.BytesIO(b"SECRETO"))
        monkeypatch.setattr(B.urllib.request, "urlopen", falla)
        with pytest.raises(ex) as e: B.Cloudbet("SECRETO").apostar("r", "PLAY_EUR", 1, 7, "x", 2)
        assert "SECRETO" not in str(e.value)
    def corta(req, timeout=0): raise TimeoutError("x")
    monkeypatch.setattr(B.urllib.request, "urlopen", corta)
    with pytest.raises(B.Dudosa): B.Cloudbet("S").apostar("r", "PLAY_EUR", 1, 7, "x", 2)


def test_la_clave_no_va_en_los_avisos():
    a = B.Avisos("canal", "SECRETO"); assert "SECRETO" not in json.dumps(a.boton("Aprobar", "si", "x", 1)) and "SECRETO" not in a.vuelta


def test_la_via_publica_es_solo_para_simular(monkeypatch):
    monkeypatch.setattr(M, "cuotas_publicas", lambda k, m: "publica")
    monkeypatch.setattr(B.Cloudbet, "_pedir", lambda s, r, c=None: "clave")
    assert B.Cloudbet("k", True).competencia("x", ["m"]) == "publica" and B.Cloudbet("k").competencia("x", ["m"]) == "clave"
    monkeypatch.setenv("CLOUDBET_KEY", "k")
    assert B.armar().casa.publica is True
