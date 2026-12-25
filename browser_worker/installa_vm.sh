#!/usr/bin/env bash
# Prepara il worker del browser di Lio su una VM Ubuntu (ARM o x86). Si puo' rilanciare senza danni.
# Uso (nella cartella del progetto copiata sulla VM):  sudo bash browser_worker/installa_vm.sh
# Prima: in Tailscale definisci il tag "tag:vm" (vedi docs/VM_ORACLE.md).
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "Lancialo con sudo."; exit 1; }

apt-get update
apt-get install -y docker.io docker-compose-v2 curl openssl
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh
tailscale ip -4 >/dev/null 2>&1 || tailscale up --advertise-tags=tag:vm   # stampa un link da aprire

# Docker puo' partire prima che Tailscale abbia il suo indirizzo: permetti il bind comunque
echo 'net.ipv4.ip_nonlocal_bind=1' > /etc/sysctl.d/99-lio.conf
sysctl -q --system

IP="$(tailscale ip -4 | head -n1)"
umask 077
TOKEN="$(sed -n 's/^BROWSER_TOKEN=//p' .env 2>/dev/null || true)"
[ -n "$TOKEN" ] || TOKEN="$(openssl rand -hex 24)"
printf 'BROWSER_TOKEN=%s\nBIND_IP=%s\n' "$TOKEN" "$IP" > .env

docker compose up -d --build
echo
echo "Fatto. In istanze.yaml di Lio:  browser_url: http://$IP:5060"
echo "Il token e' in $(pwd)/.env (riga BROWSER_TOKEN): copialo in secrets.yaml, non mandarlo a nessuno."
