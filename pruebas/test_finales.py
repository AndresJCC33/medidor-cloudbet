import json
from datetime import timedelta
import finales as F
import vigia as V
from test_avisador import INI, T0, m  # noqa: F401


def espn(h, a, st="post", per=4, name="STATUS_FINAL", ok=True, ls=None):
    c = [dict(homeAway=k, score=str(p), linescores=[dict(value=y) for y in (ls or [[], []])[i]]) for i, (k, p) in enumerate((("home", h), ("away", a)))]
    return dict(competitions=[dict(competitors=c, status=dict(period=per, type=dict(state=st, completed=ok, name=name)))])


def listo(m, id_="NFL|CAR|SEA|d", dep="NFL", extra=None):
    m.f["vivo_enlaces.json"] = dict(juegos={id_: "football/nfl/1"})
    m.f["juegos_analisis.json"] = dict(juegos=[dict(id=id_, deporte=dep, liga=dep, local="Carolina Panthers", visita="Seattle Seahawks", inicio=INI.isoformat())])
    m.r = [espn(0, 0, "in", 1, ok=False)]
    m.a.abrir = lambda u: m.r[0]


def corre(m, n=3):
    for _ in range(n):
        m.t += timedelta(seconds=60); m.a.finales()


def pedido(j, n, quien="yo"): return dict(number=n, title="Avisar: x", body=f"juego: {j}\r\n", user=dict(login=quien))


def nuevos(m): return [e for e in m.av.env if e["t"][0] in "✅❌⚪⏸" or " – " in e["t"]]


def test_puesta_gana_al_instante_y_una_vez(m):
    listo(m); m.a.vuelta(); m.av.tocar("La puse", m.t); m.pasa(1); m.t = INI + timedelta(hours=2); corre(m); assert not nuevos(m)
    m.r[0] = espn(24, 20); corre(m, 1); assert not nuevos(m)          # una sola lectura no basta
    corre(m); assert len(nuevos(m)) == 1
    e = nuevos(m)[0]; assert e["t"] == "✅ Se dio: Panthers gana" and "Final: Panthers 24 – 20 Seahawks · +1,80 u" in e["x"] and "Vas +1,80 u en 1" in e["x"]
    m.f["resultados.json"] = {"a": dict(deporte="NFL", inicio=INI.isoformat(), local="Carolina Panthers", visita="Seattle Seahawks", gl=24, gv=20)}
    m.pasa(5); m.pasa(60); corre(m); assert len(nuevos(m)) == 1 and not any("Ganada" in e["t"] for e in m.av.env) and m.x()["estado"] == "terminada"


def test_marcador_corregido(m):
    listo(m); m.a.vuelta(); m.av.tocar("La puse", m.t); m.pasa(1); m.t = INI + timedelta(hours=2)
    m.r[0] = espn(24, 20); corre(m, 1); m.r[0] = espn(24, 26); corre(m, 1); assert not nuevos(m)
    corre(m, 1); assert nuevos(m)[0]["t"].startswith("❌ No se dio")


def test_campana(m, monkeypatch):
    listo(m); m.f["pick_dale.json"]["ahora"] = []; L = [pedido("NFL|CAR|SEA|d", 1), pedido("INVENTADO", 2), pedido("NFL|CAR|SEA|d", 3, "otro")]
    assert m.a.pedidos(L, "yo") == []                                  # aún sin juegos leídos: espera
    m.a.vuelta(); cerrados = []; monkeypatch.setenv("GITHUB_TOKEN", "t"); monkeypatch.setenv("GITHUB_REPOSITORY", "yo/r")
    assert V.atender_pedidos(m.a, lambda r, d=None: L if d is None else cerrados.append((r, d["state"])))
    assert cerrados == [("/issues/1", "closed"), ("/issues/2", "closed")] and list(m.a.d["juegos"]) == ["NFL|CAR|SEA|d"]
    assert [e["t"] for e in m.av.env] == ["🔔 Te aviso al terminar"] and m.av.env[0]["x"] == "Panthers 🏠 – Seahawks · sáb 26, 5:00 pm"
    m.t = INI + timedelta(hours=3); m.r[0] = espn(10, 13); corre(m); assert [e["t"] for e in nuevos(m)] == ["Panthers 10 – 13 Seahawks"] and not m.a.d["juegos"]


def test_campana_quitar(m):
    listo(m); m.f["pick_dale.json"]["ahora"] = []; m.a.vuelta(); m.a.pedidos([pedido("NFL|CAR|SEA|d", 1)], "yo"); m.av.tocar("Quitar", m.t); m.a.atender(); assert not m.a.d["juegos"]
    m.t = INI + timedelta(hours=3); m.r[0] = espn(10, 13); corre(m); assert not nuevos(m)


def test_pick_del_centro_sin_tocar_nada(m):
    listo(m); h = dict(m.pick, estado="vivo", resultado="PENDIENTE", apuesta="Baja 36.5", meta=dict(m="tot", lado="u", linea=36.5))
    m.f["pick_dale.json"].update(ahora=[], hist={"z": h, "caido": dict(h, estado="retirado", apuesta="Alta 30")}); m.a.vuelta()
    m.t = INI + timedelta(hours=3); m.r[0] = espn(10, 13); corre(m); assert [e["t"] for e in nuevos(m)] == ["✅ Se dio: Menos de 36.5"]


def test_dos_picks_un_solo_aviso(m):
    listo(m); m.a.vuelta(); m.av.tocar("La puse", m.t); m.f["pick_dale.json"]["hist"] = {"z": dict(m.pick, estado="vivo", resultado="PENDIENTE", apuesta="Alta 50.5", meta=dict(m="tot", lado="o", linea=50.5))}; m.pasa(1)
    m.t = INI + timedelta(hours=3); m.r[0] = espn(24, 13); corre(m); assert len(nuevos(m)) == 1 and "✅ Panthers gana" in nuevos(m)[0]["x"] and "❌ Más de 50.5" in nuevos(m)[0]["x"]


def test_suspendido_y_fallo(m):
    listo(m); m.a.vuelta(); m.av.tocar("La puse", m.t); m.pasa(1); m.t = INI + timedelta(hours=1); m.a.abrir = lambda u: 1 / 0; corre(m); m.a.abrir = lambda u: m.r[0]
    m.r[0] = espn(0, 0, name="STATUS_POSTPONED", ok=False); corre(m); assert nuevos(m)[0]["t"].startswith("⏸") and "u" not in m.x()


def test_suspendido_que_sigue_avisa_tambien_el_final(m):
    listo(m); m.a.vuelta(); m.av.tocar("La puse", m.t); m.pasa(1); m.t = INI + timedelta(hours=1)
    m.r[0] = espn(0, 0, name="STATUS_ABANDONED", ok=False); corre(m, 9); assert [e["t"][0] for e in nuevos(m)] == ["⏸"]     # una sola vez
    m.pasa(1); m.r[0] = espn(7, 0, "in", 2, ok=False); corre(m, 6); m.r[0] = espn(24, 20); corre(m, 4)
    assert [e["t"][0] for e in nuevos(m)] == ["⏸", "✅"] and m.x()["estado"] == "terminada"


def test_si_no_sale_reintenta(m):
    listo(m); m.a.vuelta(); m.av.tocar("La puse", m.t); m.pasa(1); m.t = INI + timedelta(hours=3); m.r[0] = espn(24, 13); m.av.anda = False; corre(m); assert "u" not in m.x()
    m.av.anda = True; corre(m); assert m.x()["estado"] == "terminada"


def test_lecturas():
    r = lambda e, j: F.leer(e, lambda u: j)
    o = r("!soccer/ita.1/9", espn(2, 1, name="STATUS_FINAL_AET", ls=[[1, 0, 1, 0], [0, 1, 0, 0]])); assert (o["l"], o["v"], o["l90"], o["v90"]) == (1, 2, 1, 1)
    assert F.se_dio("1x2", "e", None, "Fútbol", o) == "GANADA" and F.se_dio("tot", "o", 2.5, "Fútbol", o) == "PERDIDA"
    assert F.se_dio("hcp", "v", 3.0, "NFL", dict(l=20, v=24, pro=False, l90=None, v90=None)) == "GANADA"
    assert F.se_dio("hcp", "l", -4.0, "NFL", dict(l=24, v=20, pro=False, l90=None, v90=None)) == "DEVUELTA"
    j = dict(dates=[dict(games=[dict(status=dict(abstractGameState="Final", detailedState="Postponed"), teams=dict(home={}, away={}))])]); assert r("mlb/1", j)["fase"] == "suspendido"
