#!/usr/bin/env bash
# Arranca el servidor de Manga -> Anime en este ordenador (macOS / Linux) y muestra la dirección para la app.
set -euo pipefail
cd "$(dirname "$0")/backend"

fail() { echo; echo "ERROR: $*" >&2; exit 1; }

command -v docker >/dev/null || fail "Falta Docker: https://docs.docker.com/get-docker/"
docker info >/dev/null 2>&1 || fail "Docker no está en marcha. Arráncalo y vuelve a ejecutar."

if [ ! -f .env ]; then
  secret=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 48)
  sed "s/^JWT_SECRET=.*/JWT_SECRET=${secret}/" .env.example > .env
  echo "Creado backend/.env (puedes poner ahí tu ANTHROPIC_API_KEY para traducir entre idiomas)."
fi

echo "Construyendo y arrancando el servidor (la primera vez tarda varios minutos)..."
docker compose up -d --build

printf "Esperando a que responda"
for _ in $(seq 1 90); do
  if curl -fs http://localhost:8000/v1/health >/dev/null 2>&1; then ok=1; break; fi
  printf "."; sleep 2
done
echo
[ "${ok:-0}" = 1 ] || fail "El servidor no responde. Registros: docker compose -f backend/docker-compose.yml logs api"

if [ "$(uname)" = "Darwin" ]; then
  ips=$(for i in en0 en1 en2; do ipconfig getifaddr "$i" 2>/dev/null; done)
else
  ips=$(hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^(10|172|192)\.' | grep -v '^172\.1[7-9]\.' || true)
fi

echo
echo "Servidor en marcha."
echo "En la app: Cuenta -> Servidor, escribe esta dirección y pulsa 'Probar y guardar':"
for ip in $ips; do echo "    http://$ip:8000"; done
echo "(el móvil tiene que estar en la misma wifi que este ordenador)"
echo
echo "Para pararlo:  docker compose -f backend/docker-compose.yml down"
