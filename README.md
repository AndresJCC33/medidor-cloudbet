# Avisos de TriunfoBet y medidor de Cloudbet

Proyecto aparte del Centro de Mando: solo lee los datos que esa página ya publica, nunca la modifica.

**Cloudbet está detenido desde el 23-12-2026** (sus cuotas no daban valor): el medidor y el bot ya no corren. Solo siguen los avisos de TriunfoBet.

- **Avisos de TriunfoBet** (`avisador.py`): pick → validador → aviso al teléfono con cuota mínima y enlace → tú la pones a mano → récord en [TRIUNFOBET.md](TRIUNFOBET.md). No entra a TriunfoBet ni apuesta.
- **Vigía** (`vigia.py`): el proceso que mantiene todo corriendo.
- **Medidor** (`medidor.py`): compara las cuotas de Cloudbet con el precio justo de Pinnacle. Resultado en [INFORME.md](INFORME.md).
- **Bot** (`bot.py`): pick → validador → tu aprobación → apuesta → registro.

## Modos (`ajustes.json`)

| Modo | Qué hace | Dónde corre |
|---|---|---|
| `simulado` | Anota lo que habría apostado. No manda órdenes. | GitHub |
| `ficticio` | Apuesta con el dinero de prueba de Cloudbet. | Tu servidor |
| `real` | Dinero de verdad. | Tu servidor, con `BOT_REAL=SI` |

## Qué revisa el validador, al salir el pick y otra vez al aprobarlo

Precio de Pinnacle reciente · mismo partido y sin empezar · misma apuesta y línea · valor de 3 % a 15 % · cuota de 1.70 a 4.00 · monto permitido · tiempo antes del juego · deporte permitido · sin baja clave · una apuesta por partido · topes del día · bot encendido.

## Frenos

- Tope diario: lo perdido más lo que está en juego de ese día nunca pasa de `perdida_dia`.
- `caida_maxima`: se detiene hasta que tú lo reanudes.
- Se detiene si Cloudbet rechaza 10 de las últimas 20 órdenes.
- Botón «Apagar bot» en cada aviso.
- Si se corta la conexión al apostar, pregunta por la orden: nunca la repite.
- Las primeras 100 apuestas reales piden tu aprobación, aunque los ajustes digan otra cosa.

## Claves

`CLOUDBET_KEY` va como secreto de GitHub y en el archivo protegido del servidor. Nunca en el código.
