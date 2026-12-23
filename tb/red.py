"""Lectura de archivos JSON por internet o de una carpeta local, con reintentos, espera creciente y reconexión sola."""
import json
import os
import random
import time
import urllib.error
import urllib.request

AGENTE = "CENTROBET-AUTO/1.0 (simulador personal; solo lectura)"


class SinConexion(RuntimeError):
    pass


class DatosMalos(RuntimeError):
    """El archivo llegó, pero no tiene la forma esperada."""


class Lector:
    """base: dirección https del Centro de Mando o carpeta que contiene datos/."""

    def __init__(self, base, reintentos=3, espera=2.0, dormir=time.sleep, abrir=None):
        self.base, self.reintentos, self.espera, self.dormir = base.rstrip("/"), max(1, reintentos), espera, dormir
        self.abrir = abrir or self._abrir
        if not self.es_carpeta and not self.base.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise ValueError("El origen debe ser una dirección https o una carpeta")

    @property
    def es_carpeta(self):
        return "://" not in self.base

    @staticmethod
    def _abrir(url):
        pide = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Cache-Control": "no-cache"})
        with urllib.request.urlopen(pide, timeout=30) as r:
            return r.read(40_000_000)

    def json(self, ruta, obligatorio=True):
        if self.es_carpeta:
            try:
                with open(os.path.join(self.base, ruta), encoding="utf-8") as f:
                    return json.load(f)
            except FileNotFoundError:
                if obligatorio:
                    raise SinConexion(f"No está {ruta}") from None
                return None
            except ValueError as e:
                raise DatosMalos(f"{ruta} está dañado: {e}") from None
        ultimo = None
        for i in range(self.reintentos):
            try:
                return json.loads(self.abrir(f"{self.base}/{ruta}?t={int(time.time() // 60)}").decode("utf-8"))
            except urllib.error.HTTPError as e:
                ultimo = f"respuesta {e.code}"
                if e.code == 404 and not obligatorio:
                    return None
                if e.code in (401, 403, 404):   # insistir no lo arregla
                    break
            except ValueError:
                ultimo = "el archivo llegó incompleto"
            except OSError as e:
                ultimo = type(e).__name__
            if i + 1 < self.reintentos:
                self.dormir(self.espera * 2 ** i + random.random())
        raise SinConexion(f"No se pudo leer {ruta}: {ultimo}")
