#!/bin/bash
# Instala el bot en un servidor Ubuntu tuyo (en un país que Cloudbet acepte). Queda encendido siempre, en modo FICTICIO.
# Uso, dentro del servidor:  curl -fsSLO https://raw.githubusercontent.com/AndresJCC33/medidor-cloudbet/main/instalar.sh && sudo bash instalar.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Córrelo con sudo"; exit 1; }
DIR=/opt/bot-cloudbet
VARS=/etc/bot-cloudbet.env
apt-get update -qq && apt-get install -y -qq git python3 >/dev/null
id botcb >/dev/null 2>&1 || useradd --system --home "$DIR" --shell /usr/sbin/nologin botcb
if [ -d "$DIR/.git" ]; then
  systemctl stop bot-cloudbet 2>/dev/null || true
  cp "$DIR/ajustes.json" /root/ajustes-bot.json
  git -C "$DIR" -c safe.directory="$DIR" fetch -q origin main
  git -C "$DIR" -c safe.directory="$DIR" checkout -q -f origin/main -- bot.py medidor.py nombres.py
  cp /root/ajustes-bot.json "$DIR/ajustes.json"
else
  git clone -q https://github.com/AndresJCC33/medidor-cloudbet "$DIR"
  rm -f "$DIR/datos/bot.json"      # lo simulado se queda en GitHub: aquí se empieza de cero
  sed -i 's/"modo": "simulado"/"modo": "ficticio"/' "$DIR/ajustes.json"
fi
if [ ! -f "$VARS" ]; then
  read -rsp "Clave de Cloudbet (no se ve al pegarla): " CLAVE </dev/tty; echo
  CANAL="cb-$(python3 -c 'import secrets; print(secrets.token_hex(12))')"
  ( umask 077; printf 'CLOUDBET_KEY=%s\nBOT_CANAL=%s\n' "$CLAVE" "$CANAL" > "$VARS" )
  unset CLAVE
fi
chown -R botcb: "$DIR"
cat > /etc/systemd/system/bot-cloudbet.service <<UNIDAD
[Unit]
Description=Bot de Cloudbet
After=network-online.target
Wants=network-online.target
[Service]
User=botcb
WorkingDirectory=$DIR
EnvironmentFile=$VARS
ExecStart=/usr/bin/python3 -u $DIR/bot.py servir
Restart=always
RestartSec=30
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=$DIR
[Install]
WantedBy=multi-user.target
UNIDAD
systemctl daemon-reload
systemctl enable -q --now bot-cloudbet
sleep 5
echo "Canal privado para tus avisos (suscríbete en la app ntfy y no lo compartas):"
grep '^BOT_CANAL=' "$VARS" | cut -d= -f2
systemctl --no-pager --lines=5 status bot-cloudbet || true
