"""Motor de validación: cada recomendación pasa por todos los controles antes de simularse. Un solo «no» la frena.

Los controles dejan escrito qué se comparó, para poder revisar después por qué se operó o no.
"""
from dataclasses import dataclass, field

from . import destino, mercados, tiempo


@dataclass
class Veredicto:
    ok: bool = False
    final: bool = False          # True: ya no tiene arreglo (empezó, mercado que no existe…); False: se vuelve a mirar
    motivo: str = ""
    controles: list = field(default_factory=list)
    evento: object = None
    cuota: float | None = None
    valor: float | None = None

    def paso(self, nombre, ok, detalle, final=False):
        self.controles.append({"control": nombre, "ok": bool(ok), "detalle": detalle})
        if not ok and not self.motivo:
            self.motivo, self.final = f"{nombre}: {detalle}", final
        return ok


def validar(r, cartelera, cfg, ahora):
    v = Veredicto()
    ini = tiempo.leer(r.inicio)
    if r.sin_hora:
        ini = ini.replace(hour=23, minute=59)
    falta = tiempo.minutos(ahora, ini)
    if not v.paso("Por empezar", falta >= cfg["validacion.minutos_antes"],
                  f"faltan {falta:.0f} min" if falta >= 0 else "ya empezó", final=True):
        return v
    edad = tiempo.minutos(cartelera.generado, ahora) if cartelera.generado else 1e9
    if not v.paso("Cuotas frescas", -5 <= edad <= cfg["validacion.max_antiguedad_min"],
                  f"leídas hace {edad:.0f} min" if edad < 1e8 else "sin hora de lectura"):
        return v
    h = destino.buscar(r, cartelera, cfg)
    if not v.paso("Mismo partido", h.evento, f"{h.evento.nombre} ({h.puntos:.0%})" if h.evento else h.motivo):
        return v
    v.evento = h.evento
    falta_tb = tiempo.minutos(ahora, h.evento.inicio)
    if not v.paso("Hora en TriunfoBet", falta_tb >= cfg["validacion.minutos_antes"], h.evento.inicio.strftime("%d-%m %H:%M"), final=falta_tb < 0):
        return v
    todas = destino.cuotas(h)
    sel = (r.mercado, r.lado, r.linea)
    if sel not in todas:
        lineas = sorted({k[2] for k in todas if k[0] == r.mercado and k[2] is not None})
        txt = "ese mercado no está abierto"
        if lineas:
            vis = [x if r.lado != "v" else -x for x in lineas]
            txt = "no tiene esa línea; ofrece " + ", ".join(f"{x:+g}" if r.mercado == "hcp" else f"{x:g}" for x in vis[:4])
        v.paso("Mercado y línea exactos", False, txt)
        return v
    v.cuota = todas[sel]
    v.paso("Mercado y línea exactos", True, f"{r.apuesta} a {v.cuota:.2f}")
    if r.linea is not None and not v.paso("Línea entera o media", not (r.linea * 4) % 2, f"{r.linea:g}", final=True):
        return v
    mg = mercados.margen(todas, r.mercado, r.linea)
    if not v.paso("Precio normal", mg is None or -0.02 <= mg <= 0.25,
                  "sin comparación" if mg is None else f"margen de la casa {mg:.1%}"):
        return v
    if not v.paso("Probabilidad conocida", r.p is not None, f"{r.p:.1%}" if r.p is not None else "el pick no la trae"):
        return v
    v.valor = round(r.p * v.cuota - 1, 4)
    if not v.paso("Valor suficiente", v.valor >= cfg["validacion.valor_minimo"] - 1e-9,
                  f"{v.valor:+.1%} (mínimo {cfg['validacion.valor_minimo']:+.1%})"):
        return v
    if r.cuota:
        dif = v.cuota / r.cuota - 1
        if not v.paso("Cuota parecida a la del pick", -cfg["validacion.caida_cuota_max"] - 1e-9 <= dif <= cfg["validacion.subida_cuota_max"] + 1e-9,
                      f"{v.cuota:.2f} contra {r.cuota:.2f} ({dif:+.1%})"):
            return v
    v.ok = True
    return v
