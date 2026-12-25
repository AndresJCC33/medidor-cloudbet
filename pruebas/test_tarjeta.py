import io, json, threading, urllib.parse
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from PIL import Image
import bot as B
import finales as F
import tarjeta as T
from test_avisador import INI, m  # noqa: F401
from test_finales import corre, espn, listo, nuevos, pedido

G = dict(deporte="NBA", liga="NBA", local="New York Knicks", visita="San Antonio Spurs")
COL = {"New York Knicks": ["#1d428a", "#f58426"], "San Antonio Spurs": ["#000000", "#c4ced4"], "Golden State Warriors": ["#fdb927", "#1d428a"], "Denver Nuggets": ["#0e2240", "#fec524"]}


def logo(c):
    b = io.BytesIO(); Image.new("RGBA", (300, 300), c).save(b, "PNG"); return b.getvalue()


def test_marcador_con_los_dos_logos_en_el_centro():
    T._LOGOS.clear(); u = {"New York Knicks": "a", "San Antonio Spurs": "b"}
    b = T.dibujar(G, dict(l=91, v=93), ("Knicks", "Spurs"), u, COL, lambda x: logo((255, 0, 0, 255) if x == "a" else (0, 255, 0, 255)))
    im = Image.open(io.BytesIO(b)).convert("RGB")
    assert im.size == (1200, 600) and len(b) < 100_000 and T.nombre(b) == "marcador.png"
    assert im.getpixel((412, 262)) == (255, 0, 0) and im.getpixel((788, 262)) == (0, 255, 0)       # dentro del cuadro 300–900 de la miniatura


@pytest.mark.parametrize("n", [("Wolverhampton Wanderers", "Başakşehir"), ("Śląsk", "Østerbro"), ("", "X")])
def test_sin_logo_nombres_raros_y_marcadores_largos(n):
    assert T.dibujar(dict(liga="x", local="a", visita="b"), dict(l=134, v=0), n, abrir=lambda u: 1 / 0)[:4] == b"\x89PNG"
    assert T.dibujar(G, dict(l=1, v=1), n, {"New York Knicks": "roto"}, abrir=lambda u: b"no es imagen")


def test_colores_que_se_leen_y_no_se_confunden():
    assert T.color(COL["Golden State Warriors"]) == (29, 66, 138) and T.color(COL["San Antonio Spurs"]) == (196, 206, 212)
    assert T.color(["#1d428a"], (29, 66, 138)) != (29, 66, 138) and T._luz(T._fondo((255, 255, 255))) < .37


def test_solo_baja_logos_de_los_sitios_conocidos():
    for u in ("http://a.espncdn.com/x.png", "https://otro.com/x.png", "file:///etc/passwd"):
        with pytest.raises(ValueError): T.bajar(u)


def test_texto_del_final():
    f = lambda g, l, v: F.mensaje(g, dict(fase="final", l=l, v=v, pro=False, l90=None, v90=None), [])
    assert f(G, 91, 93) == ("Knicks 91 – 93 Spurs", "Final · NBA · Ganó Spurs por 2 · Total 184")
    S = dict(deporte="Fútbol", liga="Italia · Serie A", local="Lazio", visita="Inter")
    assert f(S, 1, 1)[1] == "Final · Serie A · Empate" and f(S, 2, 1)[1] == "Final · Serie A · Ganó Lazio"


def test_el_final_lleva_imagen_y_si_falla_sale_igual(m, monkeypatch):
    listo(m); m.a.vuelta(); m.a.pedidos([pedido("NFL|CAR|SEA|d", 1)], "yo"); m.t = INI + timedelta(hours=3); m.r[0] = espn(10, 13); corre(m)
    assert nuevos(m)[-1]["img"][0] == "marcador.png"
    monkeypatch.setattr(T, "dibujar", lambda *a, **k: 1 / 0)
    assert m.a.marcador(G, dict(fase="final", l=1, v=2)) is None and m.a.marcador(G, dict(fase="suspendido", l=1, v=2)) is None


@pytest.fixture
def ntfy(monkeypatch):
    v = dict(ok=True, r=[])

    class H(BaseHTTPRequestHandler):
        def _x(s):
            b = s.rfile.read(int(s.headers["Content-Length"])); v["r"].append((s.command, s.path, s.headers["Content-Type"], b))
            s.send_response(200 if v["ok"] or s.command == "POST" else 413); s.end_headers()
        do_PUT = do_POST = _x
        def log_message(s, *a): pass
    h = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=h.serve_forever, daemon=True).start()
    monkeypatch.setattr(B, "NTFY", f"http://127.0.0.1:{h.server_port}"); yield v; h.shutdown()


def test_envio_con_imagen(ntfy):
    a = B.Avisos("canal", "k"); assert a.enviar("Knicks 91 – 93 Spurs", "Ganó Spurs\nVas +1 u", abrir="https://x/#a", imagen=("marcador.png", b"PNG"))
    (c, p, t, b), = ntfy["r"]; u = urllib.parse.urlparse(p); q = dict(urllib.parse.parse_qsl(u.query))
    assert (c, u.path, t, b) == ("PUT", "/canal", "image/png", b"PNG")
    assert q == dict(title="Knicks 91 – 93 Spurs", message="Ganó Spurs\nVas +1 u", priority="4", filename="marcador.png", click="https://x/#a")


def test_si_ntfy_no_acepta_la_imagen_sale_el_aviso_de_siempre(ntfy):
    ntfy["ok"] = False; assert B.Avisos("canal", "k").enviar("t", "x", imagen=("marcador.png", b"PNG"))
    assert [r[0] for r in ntfy["r"]] == ["PUT", "POST"] and json.loads(ntfy["r"][1][3])["title"] == "t"
