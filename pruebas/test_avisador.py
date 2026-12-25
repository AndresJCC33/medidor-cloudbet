import copy, json, os, sys
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
import avisador as A
import bot as B
import vigia as V
from tb import tiempo

T0 = datetime(2026, 12, 26, 12, 0, tzinfo=tiempo.CARACAS)
INI = T0 + timedelta(hours=5)


class Av(B.Avisos):
    def __init__(s): super().__init__("c", "k"); s.env, s.buzon, s.anda = [], [], True
    def enviar(s, t, x, botones=(), prioridad=4, abrir=None, imagen=None): s.env.append(dict(t=t, x=x, b=list(botones), abrir=abrir, img=imagen)); return s.anda
    def respuestas(s, d): return s.buzon
    def tocar(s, nombre, ahora, i=-1):
        b = next(z for z in [e for e in s.env if any(z["label"] == nombre for z in e["b"])][i]["b"] if z["label"] == nombre)
        s.buzon.append(dict(id=str(len(s.buzon)), time=int(ahora.timestamp()), message=b["body"]))


class Lec:
    base = "x"
    def __init__(s, f): s.f = f
    def json(s, r, obligatorio=True): return copy.deepcopy(s.f.get(r.split("/")[-1]))


class Mundo:
    def __init__(s, tmp):
        s.t, s.av = T0, Av()
        s.pick = dict(juego="NFL|CAR|SEA|d", deporte="NFL", liga="NFL", inicio=INI.isoformat(), sin_hora=False, local="Carolina Panthers", visita="Seattle Seahawks", id="r1", cat="dale", tipo="precio",
                      apuesta="Carolina Panthers gana", casa="TriunfoBet", cuota=2.8, p=.38, ev=.064, meta=dict(m="ml", lado="l"), url_tb="https://triunfobet.com/altenar#/event/9", tb=dict(conf=True), testigo=dict(quien="DraftKings", ev=.041))
        s.ev = dict(id=9, dep="Fútbol americano", torneo="NFL", pais="Estados Unidos", sid=75, cat=666, champ=1, inicio=INI.isoformat(), local="CAR Panthers", visita="SEA Seahawks", ml=[2.8, None, 1.45])
        s.f = {"pick_dale.json": dict(generado=T0.isoformat(), ahora=[s.pick], hist={"r1": {}}), "triunfobet.json": dict(generado=T0.isoformat(), eventos=[s.ev]), "juegos_analisis.json": dict(juegos=[]), "resultados.json": {}}
        s.ruta = str(tmp / "tb.json"); s.a = s.nuevo()

    def nuevo(s): return A.Avisador(s.av, reloj=lambda: s.t, ruta=s.ruta, lector=Lec(s.f))
    def pasa(s, m, fresco=True):
        s.t += timedelta(minutes=m)
        if fresco: s.f["triunfobet.json"]["generado"] = s.t.isoformat()
        s.a.atender(); s.a.vuelta()
    def x(s): return next(iter(s.a.d["picks"].values()))


@pytest.fixture
def m(tmp_path): return Mundo(tmp_path)


def test_aviso_completo_y_una_sola_vez(m):
    m.a.vuelta(); m.pasa(1); m.a = m.nuevo(); m.pasa(1)
    assert len(m.av.env) == 1
    e = m.av.env[0]
    assert "Carolina Panthers gana" in e["x"] and "2.80 (+180)" in e["x"] and "paga menos de 2.72" in e["x"] and "/event/9" in e["abrir"]
    assert [b["label"] for b in e["b"]] == ["La puse", "No la puse", "Pausar"]
    assert "Pinnacle y DraftKings de acuerdo en dos lecturas · con DraftKings: +4,1 %" in e["x"]
    assert 2.72 * .38 - 1 >= .03 > 2.70 * .38 - 1


@pytest.mark.parametrize("cambio", [
    lambda m: m.ev.update(ml=[2.6, None, 1.5]), lambda m: m.ev.update(ml=[3.5, None, 1.3]), lambda m: m.ev.update(local="GB Packers"), lambda m: m.ev.pop("ml"),
    lambda m: m.f["triunfobet.json"].update(generado=(T0 - timedelta(minutes=40)).isoformat()),
    lambda m: m.f["juegos_analisis.json"]["juegos"].append(dict(id="NFL|CAR|SEA|d", bajas_graves=dict(l=["Bryce Young: fuera"], v=[]))),
    lambda m: m.pick.update(casa="Unibet", tb=dict(conf=False)), lambda m: m.pick.update(inicio=(T0 + timedelta(minutes=2)).isoformat()), lambda m: m.pick.update(cat="prueba"), lambda m: m.pick.pop("testigo")])
def test_lo_que_no_pasa_no_suena(m, cambio):
    cambio(m); m.a.vuelta(); assert not m.av.env and not m.a.d["picks"]


def test_viento_que_vuelve(m):
    m.pick.update(tipo="viento"); m.pick.pop("testigo"); m.a.vuelta(); m.f["pick_dale.json"]["ahora"] = []; m.pasa(5); assert m.x()["estado"] == "caido"
    m.f["pick_dale.json"]["ahora"] = [m.pick]; m.pasa(60); assert m.x()["estado"] == "avisado" and "VOLVIÓ" in m.av.env[-1]["t"] and m.av.env[-1]["b"]; n = len(m.av.env); m.pasa(5); assert len(m.av.env) == n


def test_cierre_solo_posterior(m):
    m.a.vuelta(); m.f["pick_dale.json"]["hist"]["r1"]["cierre"] = {"t": T0.isoformat(), "p": .5}; m.pasa(5); assert "pc" not in m.x()
    m.f["pick_dale.json"]["hist"]["r1"]["cierre"] = {"t": m.t.isoformat(), "p": .4}; m.pasa(5); assert m.x()["pc"] == .4


def test_la_puse_y_se_califica(m):
    m.a.vuelta(); m.av.tocar("La puse", m.t); m.pasa(3); assert m.x()["estado"] == "puesta"
    m.f["pick_dale.json"].update(ahora=[], hist={"r1": {"cierre": {"p": .40}}}); m.pasa(5)
    assert m.x()["estado"] == "puesta" and not any("Ya no" in e["t"] for e in m.av.env)      # si ya la pusiste no molesta
    m.f["resultados.json"] = {"1": dict(deporte="NFL", inicio=INI.isoformat(), local="Carolina Panthers", visita="Seattle Seahawks", gl=24, gv=20, detalle="Final")}
    m.t = INI; m.pasa(200)
    assert m.x()["u"] == 1.8 and "Ganada +1,80 u" in m.av.env[-1]["t"] and "+12,0 %" in m.a.informe()
    n = len(m.av.env); m.pasa(1); assert len(m.av.env) == n


def test_se_cae_y_avisa_una_vez(m):
    m.a.vuelta(); m.ev.update(ml=[2.6, None, 1.5]); m.pasa(10); m.pasa(10)
    assert [e["t"][:1] for e in m.av.env] == ["🟢", "🔴"] and "2.60" in m.av.env[-1]["x"]
    m.av.tocar("La puse", m.t); m.pasa(1); assert m.x()["estado"] == "puesta"                    # la había puesto antes de que se cayera


def test_sin_cuotas_frescas_no_se_da_por_caido(m):
    m.a.vuelta(); m.pasa(45, fresco=False); assert m.x()["estado"] == "avisado" and len(m.av.env) == 1


def test_silencio_y_luego_sale(m):
    m.t = T0.replace(hour=23, minute=30); i = m.t + timedelta(hours=14); m.pick["inicio"] = m.ev["inicio"] = i.isoformat()
    m.f["triunfobet.json"]["generado"] = m.t.isoformat(); m.a.vuelta(); assert not m.av.env
    m.pasa(60 * 7 + 31); assert len(m.av.env) == 1


def test_pausar_y_reanudar(m):
    m.a.vuelta(); m.av.tocar("Pausar", m.t); m.pasa(1)
    p2 = dict(m.pick, id="r2", juego="NFL|X", local="Denver Broncos", visita="Buffalo Bills", apuesta="Denver Broncos gana", url_tb=""); e2 = dict(m.ev, id=10, local="DEN Broncos", visita="BUF Bills")
    m.f["pick_dale.json"]["ahora"].append(p2); m.f["triunfobet.json"]["eventos"].append(e2); m.pasa(1); assert len(m.a.d["picks"]) == 1
    m.av.tocar("Reanudar", m.t); m.pasa(1); assert len(m.a.d["picks"]) == 2


def test_topes(m):
    for i in range(3): m.a.d["picks"][f"k{i}"] = dict(id=str(i), juego=f"j{i}", estado="terminada", puesta=T0.isoformat(), t=T0.isoformat(), u=-1.0, inicio=T0.isoformat(), ref="")
    m.a.vuelta(); assert not m.av.env and "3.0 unidades perdidas" in m.a.freno()
    for i in range(3): m.a.d["picks"][f"k{i}"]["puesta"] = (T0 - timedelta(days=1)).isoformat()
    m.a.vuelta(); assert len(m.av.env) == 1


def test_si_el_aviso_falla_lo_reintenta(m):
    m.av.anda = False; m.a.vuelta(); assert not m.a.d["picks"]
    m.av.anda = True; m.pasa(1); assert len(m.a.d["picks"]) == 1


def test_respuesta_falsa(m):
    m.a.vuelta(); m.av.buzon.append(dict(id="z", time=1, message=f"si.{m.x()['id']}.9999999999.aaaa")); m.pasa(1); assert m.x()["estado"] == "avisado"


def test_vigia(m, monkeypatch):
    n, ver, mem = [], ["a"], {}; m.a.base = lambda u: None
    monkeypatch.setattr(m.a, "vuelta", lambda: n.append(1) or True)
    p = lambda t: V.paso(m.a, mem, t, lambda: ver[0])
    assert p(1000) and len(n) == 1 and not p(1060)              # nada nuevo: no repite
    ver[0] = "b"; assert p(1120) and len(n) == 2                # datos nuevos: revisa enseguida
    p(1430); assert len(n) == 3                                 # y cada 5 minutos aunque no haya nada nuevo


def test_vigia_sin_cloudbet():
    d = os.path.dirname(A.__file__)
    assert "medidor.py" not in open(d + "/vigia.py").read() and "CLOUDBET" not in open(d + "/.github/workflows/vigia.yml").read()


def test_no_toca_triunfobet():
    d = os.path.dirname(A.__file__)
    for f in ["avisador.py", "vigia.py"] + ["tb/" + x for x in os.listdir(d + "/tb") if x.endswith(".py")]:
        t = open(os.path.join(d, f), encoding="utf-8").read()
        assert "playwright" not in t.lower() and "selenium" not in t.lower()
    assert "triunfobet.com" not in open(d + "/tb/red.py").read() + open(d + "/vigia.py").read()


def test_senal_de_vida(tmp_path):
    r, mem = str(tmp_path / "v.json"), {}
    assert V.senal(mem, 1000, r) and not V.senal(mem, 1800, r) and V.senal(mem, 1900, r)
    assert datetime.fromisoformat(json.load(open(r))["t"]).timestamp() == 1900


def test_tocar_varias_veces_y_arrepentirse(m):
    m.a.vuelta()
    for _ in range(3): m.av.tocar("La puse", m.t)
    m.pasa(1); assert sum("Anotada" in e["t"] for e in m.av.env) == 1
    m.av.tocar("No la puse", m.t); m.pasa(1); assert m.x()["estado"] == "descartada" and m.x()["puesta"] is None and "Quitada" in m.av.env[-1]["t"]
