import ast, copy, io, os, sys, urllib.error
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
import medidor as M

UTC = timezone.utc
AHORA = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)
INI = AHORA + timedelta(hours=2)


def sel(o, pr, params="", st="SELECTION_ENABLED"):
    return {"outcome": o, "params": params, "price": pr, "minStake": .1, "maxStake": 500, "probability": .5, "status": st, "side": "BACK"}


def mk(per, *s):
    return {"submarkets": {per: {"sequence": "1", "selections": list(s)}}}


def evento(local, visita, markets, ini=INI, estado="TRADING"):
    return {"id": 1, "home": {"name": local}, "away": {"name": visita}, "status": estado, "startTime": ini.isoformat().replace("+00:00", "Z"), "cutoffTime": ini.isoformat(), "markets": markets}


def partido(**k):
    p = dict(id="x1", local="Wolverhampton Wanderers", visita="Manchester United", inicio=INI.astimezone(M.CCS).isoformat(), act=(AHORA - timedelta(minutes=5)).isoformat(),
             lados=[dict(clave="Wolverhampton Wanderers", p=.25), dict(clave="Draw", p=.25), dict(clave="Manchester United", p=.5)],
             hcp=dict(linea=.5, p_local=.52), tot=dict(linea=2.5, p_over=.55))
    p.update(k)
    return p


def precios(p, clave="soccer_epl", dep="Fútbol", gen=None):
    return dict(generado=(gen or AHORA).isoformat(), ligas=[dict(clave=clave, nombre="Liga", deporte=dep, partidos=[p])])


DOC_FUT = {"categories": [
    {"name": "England", "key": "england", "competitions": [{"name": "Premier League", "key": "soccer-england-premier-league", "eventCount": 9},
        {"name": "Premier League Women", "key": "w", "eventCount": 9}, {"name": "Premier League U21", "key": "u", "eventCount": 9}, {"name": "League One", "key": "l1", "eventCount": 3}]},
    {"name": "Russia", "key": "russia", "competitions": [{"name": "Premier League", "key": "ru", "eventCount": 9}]},
    {"name": "Spain", "key": "spain", "competitions": [{"name": "LaLiga", "key": "es1", "eventCount": 9}, {"name": "LaLiga 2", "key": "es2", "eventCount": 9}]},
    {"name": "Germany", "key": "germany", "competitions": [{"name": "Bundesliga", "key": "de1", "eventCount": 9}, {"name": "2. Bundesliga", "key": "de2", "eventCount": 9}]}]}
FUT = {"soccer.match_odds": mk("period=ft", sel("home", 4.4), sel("draw", 3.6), sel("away", 1.9)),
       "soccer.asian_handicap": mk("period=ft", sel("home", 1.9, "handicap=0.5"), sel("away", 1.95, "handicap=0.5"), sel("home", 1.5, "handicap=1")),
       "soccer.total_goals": mk("period=ft", sel("over", 1.8, "total=2.5"), sel("under", 2.0, "total=2.5"), sel("over", 3, "total=3.5"))}


def correr(p, evs, doc=None, ahora=AHORA, **k):
    doc = {} if doc is None else doc
    r = M.medir(precios(p, **k), doc, lambda d: DOC_FUT if d == "soccer" else {"categories": [{"name": "USA", "key": "usa", "competitions": [
        {"name": "NBA", "key": "nba"}, {"name": "NFL", "key": "nfl"}, {"name": "NCAA", "key": "nc"}, {"name": "NHL", "key": "nhl"}]}]}, lambda c, m: {"events": evs}, ahora)
    return doc, r


def test_ligas():
    assert M.competencias(DOC_FUT, "soccer_epl") == ["soccer-england-premier-league"]
    assert M.competencias(DOC_FUT, "soccer_spain_la_liga") == ["es1"] and M.competencias(DOC_FUT, "soccer_spain_segunda_division") == ["es2"]
    assert M.competencias(DOC_FUT, "soccer_germany_bundesliga") == ["de1"] and M.competencias(DOC_FUT, "soccer_germany_bundesliga2") == ["de2"]


def test_compara_la_misma_apuesta():
    doc, (r, v) = correr(partido(), [evento("Wolves", "Man United", FUT)])
    ap = doc["obs"]["x1"]["ap"]
    base = {k: (a["cuota"], a["p"]) for k, a in ap.items() if not a.get("valor")}
    assert base == {"ml|l|None": (4.4, .25), "ml|e|None": (3.6, .25), "ml|v|None": (1.9, .5), "hcp|l|0.5": (1.9, .52), "hcp|v|0.5": (1.95, .48),
                    "tot|o|2.5": (1.8, .55), "tot|u|2.5": (2.0, .45)}
    assert [k for k in ap if k.endswith("|valor")] == ["ml|l|None|valor"]     # 4,4 × 0,25 = +10 %


def test_equipos_al_reves():
    ev = evento("Man United", "Wolves", {"soccer.match_odds": mk("period=ft", sel("home", 1.9), sel("draw", 3.6), sel("away", 4.4)),
                                       "soccer.asian_handicap": mk("period=ft", sel("home", 1.95, "handicap=-0.5"), sel("away", 1.9, "handicap=-0.5"))})
    ap = correr(partido(), [ev])[0]["obs"]["x1"]["ap"]
    assert ap["ml|l|None"]["cuota"] == 4.4 and ap["ml|v|None"]["cuota"] == 1.9
    assert ap["hcp|l|0.5"]["cuota"] == 1.9 and ap["hcp|v|0.5"]["cuota"] == 1.95


@pytest.mark.parametrize("ev", [
    evento("Leeds United", "Manchester City", FUT), evento("Wolves", "Man United", FUT, ini=INI + timedelta(hours=5)),
    evento("Wolves", "Man United", FUT, estado="TRADING_LIVE"), evento("Wolves W", "Man United W", FUT)])
def test_no_es_ese_partido(ev):
    assert not correr(partido(), [ev])[0]["obs"]


def test_dos_iguales_no_se_adivina():
    assert not correr(partido(), [evento("Wolves", "Man United", FUT), evento("Wolves", "Man United", FUT)])[0]["obs"]


def test_pinnacle_viejo_no_se_usa():
    assert not correr(partido(act=(AHORA - timedelta(minutes=40)).isoformat()), [evento("Wolves", "Man United", FUT)])[0]["obs"]


def test_mercado_de_otro_tipo_o_cerrado():
    solo2 = {"soccer.match_odds": mk("period=ft", sel("home", 4.4), sel("away", 1.9))}
    mitad = {"soccer.match_odds": mk("period=1h", sel("home", 4.4), sel("draw", 2), sel("away", 2.5))}
    cerr = {"soccer.total_goals": mk("period=ft", sel("over", 1.8, "total=2.5", "SELECTION_DISABLED"), sel("under", 2.0, "total=2.5"))}
    for m, n in ((solo2, 0), (mitad, 0), (cerr, 1)):
        assert len(correr(partido(), [evento("Wolves", "Man United", m)])[0].get("obs", {}).get("x1", {"ap": {}})["ap"]) == n


def test_eeuu_con_prorroga():
    p = partido(local="Atlanta Hawks", visita="Detroit Pistons", lados=[dict(clave="Atlanta Hawks", p=.55), dict(clave="Detroit Pistons", p=.45)], hcp=dict(linea=-2.0, p_local=.51), tot=dict(linea=219.0, p_over=.5))
    m = {"basketball.moneyline": {"submarkets": {"period=ft": {"selections": [sel("home", 9), sel("away", 9)]}, "period=ot&period=ft": {"selections": [sel("home", 1.8), sel("away", 2.05)]}}},
         "basketball.handicap": mk("period=ot&period=ft", sel("home", 1.9, "handicap=-2"), sel("away", 1.91, "handicap=-2"), sel("home", 2.2, "handicap=2"))}
    ap = correr(p, [evento("Atlanta Hawks", "Detroit Pistons", m)], clave="basketball_nba", dep="NBA")[0]["obs"]["x1"]["ap"]
    assert {k: a["cuota"] for k, a in ap.items()} == {"ml|l|None": 1.8, "ml|v|None": 2.05, "hcp|l|-2.0": 1.9, "hcp|v|-2.0": 1.91}


def test_cierre_y_primera_vez():
    ev = evento("Wolves", "Man United", FUT)
    doc, _ = correr(partido(), [ev])
    t2 = INI - timedelta(minutes=20)
    p2 = partido(act=t2.isoformat(), lados=[dict(clave="Wolverhampton Wanderers", p=.24), dict(clave="Draw", p=.25), dict(clave="Manchester United", p=.51)], tot=dict(linea=3.0, p_over=.5))
    f2 = copy.deepcopy(FUT); f2["soccer.match_odds"]["submarkets"]["period=ft"]["selections"][0]["price"] = 5
    correr(p2, [evento("Wolves", "Man United", f2)], doc, t2 + timedelta(minutes=3), gen=t2)
    v = doc["obs"]["x1"]["ap"]["ml|l|None|valor"]
    assert (v["cuota"], v["p"], v["pc"]) == (4.4, .25, .24)
    desp = INI + timedelta(hours=1)
    s = M.estadistica(doc, lambda g, a: bool(a.get("valor")), desp)
    assert s["n"] == 1 and abs(s["cierre"] - (4.4 * .24 - 1)) < 1e-9
    tot = M.estadistica(doc, lambda g, a: a["m"] == "tot" and a["linea"] == 2.5, desp)
    assert tot["n"] == 0 and tot["sin"] >= 1          # la línea cambió: no se inventa un cierre
    assert M.estadistica(doc, lambda g, a: True, AHORA)["n"] == 0    # antes del juego no se cuenta
    assert "Faltan datos: 1 de 100" in M.informe(doc, desp)


def test_un_precio_posterior_al_inicio_no_es_cierre():
    doc, _ = correr(partido(), [evento("Wolves", "Man United", FUT)])
    p2 = partido(act=(INI + timedelta(minutes=10)).isoformat(), lados=[dict(clave="Wolverhampton Wanderers", p=.9), dict(clave="Draw", p=.05), dict(clave="Manchester United", p=.05)])
    correr(p2, [], doc, INI + timedelta(minutes=12))
    assert doc["obs"]["x1"]["ap"]["ml|l|None"]["pc"] == .25


def test_la_clave_no_sale(monkeypatch, capsys):
    def falla(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 403, "SECRETO123", {}, io.BytesIO(b"SECRETO123"))
    monkeypatch.setattr(M.urllib.request, "urlopen", falla)
    with pytest.raises(RuntimeError) as e:
        M.bajar(M.CLOUDBET + "/sports", "SECRETO123")
    assert "SECRETO123" not in str(e.value) and "403" in str(e.value)
    monkeypatch.delenv("CLOUDBET_KEY", raising=False)
    with pytest.raises(M.SinClave):
        M.principal()


def test_solo_lee():
    f = open(M.__file__, encoding="utf-8").read()
    assert "bets" not in f and "account" not in f and "POST" not in f
    for n in ast.walk(ast.parse(f)):
        if isinstance(n, ast.keyword):
            assert n.arg not in ("data", "method")


def test_via_publica_sin_clave(monkeypatch):
    vio = []
    monkeypatch.setattr(M, "bajar", lambda u, clave=None: vio.append((u, clave)) or {"events": []})
    M.cuotas_publicas("basketball-usa-nba", ["a", "b"]); M.cuotas_con_clave("x", ["a"], "K")
    assert vio == [("https://www.cloudbet.com/sports-api/c/v6/sports/competitions/basketball-usa-nba/events?markets=a&markets=b&locale=en", None),
                   ("https://sports-api.cloudbet.com/pub/v2/odds/competitions/x?markets=a", "K")]


def test_cuotas_abiertas():
    ap = {"soccer.match_odds": mk("period=ft", sel("home", 0, st="SELECTION_DISABLED"))}
    assert M.abiertas([evento("A", "B", FUT), evento("C", "D", ap), evento("E", "F", FUT, estado="TRADING_LIVE")], ["soccer.match_odds"]) == (1, 2)
