"""Marcador en imagen para el aviso de fin de juego: los dos logos, los colores de cada equipo y el resultado (25-dic).

Los logos y los colores son los que ya publica el Centro de Mando. Todo lo importante de los logos y el «Final» queda en el cuadro del
centro, que es lo que el iPhone recorta para la miniatura. Si algo falla (sin Pillow, sin logo, sin red) el aviso sale igual, sin imagen.
"""
import io
import os
import re
import unicodedata
import urllib.request
from urllib.parse import urlparse

AQUI = os.path.dirname(os.path.abspath(__file__))
LETRA = os.path.join(AQUI, "fuentes", "archivo-800.ttf")
W, H = 1200, 600
SITIOS = ("a.espncdn.com", "r2.thesportsdb.com")
_LOGOS = {}


def bajar(url):
    if urlparse(url).netloc not in SITIOS or not url.startswith("https://"):
        raise ValueError("sitio de logos desconocido")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "vigia/1.0"}), timeout=8) as r:
        return r.read(3_000_000)


def _rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def _luz(c):
    return (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255


def color(cs, rival=None):
    """El color del equipo que mejor se distingue: primero uno donde el blanco se lea; ni negro, ni blanco, ni parecido al del rival."""
    cs = [_rgb(c) for c in cs or [] if re.fullmatch(r"#[0-9a-fA-F]{6}", str(c))]
    for tope in (0.5, 0.86):
        for c in cs:
            if 0.05 < _luz(c) < tope and (not rival or sum((a - b) ** 2 for a, b in zip(c, rival)) ** 0.5 > 60):
                return c
    return (74, 81, 94) if cs else (58, 63, 74)


def _fondo(c):
    """Más oscuro si hace falta, para que el marcador blanco se lea sobre cualquier color."""
    k = min(1.0, 0.36 / max(_luz(c), 0.01))
    return tuple(int(x * k) for x in c)


def _llano(t, f):
    """Cambia por su letra base lo que la tipografía no trae (ş, ł, ğ…)."""
    s = ""
    for ch in t:
        if f.getmask(ch).getbbox() is None and ch != " " or bytes(f.getmask(ch)) == bytes(f.getmask("\uffff")):
            ch = {"ł": "l", "Ł": "L", "ı": "i", "đ": "d", "ß": "ss"}.get(ch) or unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
        s += ch
    return s


def _logo(url, abrir):
    from PIL import Image
    if not url:
        return None
    if url not in _LOGOS:
        try:
            im = Image.open(io.BytesIO(abrir(url))).convert("RGBA")
            _LOGOS[url] = im.crop(im.getchannel("A").getbbox() or (0, 0, *im.size))
        except Exception as e:  # noqa: BLE001  sin logo se pone la inicial
            print("logo:", type(e).__name__)
            return None
    return _LOGOS[url]


def dibujar(g, o, corto, logos=None, colores=None, abrir=bajar):
    """PNG del marcador final. g: {liga, local, visita}; o: {l, v}; corto: (nombre local, nombre visita)."""
    from PIL import Image, ImageDraw, ImageFont
    letra = lambda n: ImageFont.truetype(LETRA, n)  # noqa: E731
    cl = color((colores or {}).get(g["local"]))
    cv = color((colores or {}).get(g["visita"]), cl)
    im = Image.new("RGB", (W, H), _fondo(cl))
    # la diagonal, con su corte negro; la máscara se hace al doble y se reduce para que el borde quede limpio
    x1, x2, c = 672, 528, 8
    for dx, col in ((-c, (10, 11, 14)), (c, _fondo(cv))):
        m = Image.new("L", (W * 2, H * 2), 0)
        ImageDraw.Draw(m).polygon([((x1 + dx) * 2, 0), (W * 2, 0), (W * 2, H * 2), ((x2 + dx) * 2, H * 2)], fill=255)
        im.paste(Image.new("RGB", (W, H), col), (0, 0), m.resize((W, H), Image.LANCZOS))
    # abajo se oscurece para los nombres
    s = Image.new("L", (1, H))
    s.putdata([int(215 * max(0.0, (y - H * 0.42) / (H * 0.58)) ** 1.1) for y in range(H)])
    im.paste(Image.new("RGB", (W, H), (8, 9, 12)), (0, 0), s.resize((W, H)))
    d = ImageDraw.Draw(im, "RGBA")
    gana = "l" if o["l"] > o["v"] else "v" if o["v"] > o["l"] else ""
    for k, eq, cx, nx, nb, an in (("l", "local", 412, 156, corto[0], "ls"), ("v", "visita", 788, 1044, corto[1], "rs")):
        tinta = (255, 255, 255) if gana in ("", k) else (176, 181, 190)
        lg = _logo((logos or {}).get(g[eq]), abrir)
        if lg:
            q = min(236 / lg.width, 236 / lg.height)
            z = lg.resize((max(1, round(lg.width * q)), max(1, round(lg.height * q))), Image.LANCZOS)
            im.paste(z, (cx - z.width // 2, 262 - z.height // 2), z)
        else:
            d.ellipse([cx - 105, 157, cx + 105, 367], fill=(0, 0, 0, 70))
            f = letra(110)
            d.text((cx, 262), _llano(nb, f)[:1].upper(), font=f, fill=(255, 255, 255, 235), anchor="mm")
        t, n = str(o[k]), 200
        while letra(n).getlength(t) > 226:
            n -= 6
        d.text((nx, 262), t, font=letra(n), fill=tinta, anchor="mm")
        n, f = 74, letra(74)
        nb = _llano(nb, f)
        while f.getlength(nb) > 462 and n > 34:
            n -= 2
            f = letra(n)
        d.text((44 if k == "l" else W - 44, 508), nb, font=f, fill=tinta, anchor=an)
        d.text((46 if k == "l" else W - 46, 567), "Local" if k == "l" else "Visitante", font=letra(36), fill=(214, 218, 226), anchor=an)
    f = letra(42)
    a = f.getlength("FINAL") / 2 + 26
    d.rounded_rectangle([600 - a, 36, 600 + a, 98], 31, fill=(8, 9, 12, 225))
    d.text((600, 68), "FINAL", font=f, fill=(255, 255, 255, 255), anchor="mm")
    b = io.BytesIO()
    im.save(b, "PNG")
    if b.tell() > 95_000:      # la app lo baja solo aunque el límite esté en 100 KB
        for q in (92, 86, 78):
            b = io.BytesIO()
            im.save(b, "JPEG", quality=q, subsampling=0)
            if b.tell() < 95_000:
                break
    return b.getvalue()


def nombre(datos):
    return "marcador.png" if datos[:4] == b"\x89PNG" else "marcador.jpg"
