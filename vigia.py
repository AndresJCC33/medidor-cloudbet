"""Vigía: un proceso que corre casi 6 horas y se releva solo (el horario programado de GitHub se atrasa o no dispara).

Cada minuto: lee lo que tocaste en los avisos y mira si el Centro de Mando publicó datos nuevos. Si los hay (o cada 5 minutos),
revisa los picks de TriunfoBet. Cada 15 segundos mira si terminó un juego con pick o marcado con la campana (finales.py).
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

import avisador as A

AQUI = os.path.dirname(os.path.abspath(__file__))
CENTRO = "AndresJCC33/centro-mando-web"
DURA_MIN = 340


def ultima_version():
    h = {"Accept": "application/vnd.github.sha", "User-Agent": "vigia/1.0"}
    if os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{CENTRO}/commits/main", headers=h), timeout=20) as r:
        return r.read().decode().strip()


def api(ruta, datos=None):
    h = {"Accept": "application/vnd.github+json", "User-Agent": "vigia/1.0", "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"]}
    r = urllib.request.Request("https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + ruta, headers=h,
                               data=None if datos is None else json.dumps(datos).encode(), method="GET" if datos is None else "PATCH")
    with urllib.request.urlopen(r, timeout=20) as f:
        return json.loads(f.read() or b"null")


def atender_pedidos(x, api=api):
    """Los juegos marcados con la campana de la página. True si hubo alguno."""
    if not os.environ.get("GITHUB_TOKEN") or not os.environ.get("GITHUB_REPOSITORY"):
        return False
    dueno = os.environ["GITHUB_REPOSITORY"].split("/")[0]
    ns = x.pedidos(api(f"/issues?state=open&per_page=30&creator={dueno}"), dueno)
    for n in ns:
        api(f"/issues/{n}", {"state": "closed"})
    return bool(ns)


def guardar_en_github(que):
    g = lambda *a: subprocess.run(["git", *a], cwd=AQUI, capture_output=True, text=True)
    g("add", "-A", "datos", "TRIUNFOBET.md", "INFORME.md")
    if g("diff", "--cached", "--quiet").returncode:
        g("commit", "-q", "-m", que)
    for i in range(4):
        if not g("push", "-q").returncode:
            return True
        g("pull", "-q", "--rebase", "-X", "theirs")
        time.sleep(2 * i + 1)
    print("no pude guardar en GitHub; lo intento en la próxima")
    return False


def paso(x, m, ahora, version=ultima_version):
    """Un minuto de trabajo. m = memoria del proceso. Devuelve True si hay algo que guardar."""
    cambio = x.atender()
    v = version()
    if v != m.get("version") or ahora - m.get("revisado", 0) >= 300:
        x.base(f"https://raw.githubusercontent.com/{CENTRO}/{v}")
        cambio = x.vuelta() or cambio
        m.update(version=v, revisado=ahora)
    return cambio


def senal(m, ahora, ruta=os.path.join(AQUI, "datos", "vivo.json")):
    """Cada 15 minutos deja constancia de que está vivo. El Centro de Mando la lee: si falta 40 minutos, vuelve a avisar él."""
    if ahora - m.get("senal", 0) < 900:
        return False
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump({"t": datetime.fromtimestamp(ahora, timezone.utc).isoformat(timespec="seconds")}, f)
    m["senal"] = ahora
    return True


def main(minutos=DURA_MIN):
    if not (os.environ.get("BOT_CANAL") or "").strip():
        print("Todavía falta el secreto BOT_CANAL: no hay a dónde avisar.")
        return
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write("listo=si\n")
    x, m, fin = A.armar(), {}, time.time() + minutos * 60
    while time.time() < fin:
        t = time.time()
        try:
            cambio = paso(x, m, t)
            cambio = x.finales() | atender_pedidos(x) | bool(cambio)
            # la señal va después de una vuelta buena: si las vueltas fallan, el Centro de Mando toma el relevo
            if senal(m, t) or cambio:
                guardar_en_github("Avisos y mediciones")
        except Exception as e:  # noqa: BLE001  un fallo no tumba la vigilancia
            print(time.strftime("%H:%M"), "fallo:", type(e).__name__, str(e)[:200], flush=True)
        # el resto del minuto, cada 15 segundos mira si tocaste un botón: la confirmación llega enseguida
        while time.time() - t < 60 and time.time() < fin:
            time.sleep(15)
            try:
                if x.atender() | x.finales():
                    guardar_en_github("Avisos y mediciones")
            except Exception as e:  # noqa: BLE001
                print(time.strftime("%H:%M"), "fallo al leer botones:", type(e).__name__, flush=True)
    guardar_en_github("Avisos y mediciones")


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else DURA_MIN)
