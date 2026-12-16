#!/bin/bash
# Generic Installer for Server Partition Multi-Tenant Control Plane (Ubuntu 22.04 / 24.04)
# Usage: sudo bash host/install.sh
set -e

if [ "$(id -u)" -ne 0 ]; then
    echo "Please run as root: sudo bash host/install.sh" >&2
    exit 1
fi

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONFIG_FILE="/etc/server-partition/config.env"

mkdir -p /etc/server-partition /opt/server-partition/docker /opt/server-partition/backend /opt/server-partition/frontend
mkdir -p /srv/partition-vms /var/lib/server-partition/empty
chmod 700 /etc/server-partition
chmod 755 /var/lib/server-partition/empty

# 1. Load or create config.env
if [ ! -f "$CONFIG_FILE" ]; then
    cp "$REPO_ROOT/config.env.example" "$CONFIG_FILE"
    chmod 600 "$CONFIG_FILE"
    echo "Created $CONFIG_FILE from config.env.example."
    echo "Edit $CONFIG_FILE with your SUPER_ADMIN_USER, SERVER_LAN_IP, and SERVER_DOMAIN, then re-run this script (or press Enter to continue with defaults)."
fi
# shellcheck disable=SC1090
source "$CONFIG_FILE"
SUPER_ADMIN_USER="${SUPER_ADMIN_USER:-admin}"

echo "[1/7] Installing required host utilities (acl, lxcfs, python3-venv)..."
apt-get update -qq || true
apt-get install -y -qq acl lxcfs python3-venv curl
systemctl enable --now lxcfs
touch /var/lib/server-partition/empty/.hushlogin
chmod 644 /var/lib/server-partition/empty/.hushlogin

if id -u "$SUPER_ADMIN_USER" >/dev/null 2>&1; then
    setfacl -m "u:${SUPER_ADMIN_USER}:rwx" -d -m "u:${SUPER_ADMIN_USER}:rwx" /srv/partition-vms
fi

echo "[2/7] Building isolated Ubuntu 24.04 VM base image..."
cp "$REPO_ROOT/docker/"* /opt/server-partition/docker/
if command -v cloudflared >/dev/null 2>&1; then
    cp "$(command -v cloudflared)" /opt/server-partition/docker/cloudflared
else
    # Fallback placeholder if cloudflared is not installed on host
    printf '#!/bin/sh\necho "Install cloudflared inside your VM from https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"\nexit 1\n' > /opt/server-partition/docker/cloudflared
    chmod 755 /opt/server-partition/docker/cloudflared
fi
docker build -t server-partition/ubuntu-vm:24.04 -f /opt/server-partition/docker/Dockerfile.vm /opt/server-partition/docker

echo "[3/7] Installing SSH & Web Terminal (/ubuntu/) smart tenant router..."
getent group vmusers >/dev/null || groupadd vmusers

cp "$REPO_ROOT/host/net-guard.sh" /usr/local/sbin/partition-net-guard.sh
cp "$REPO_ROOT/host/port-guard.sh" /usr/local/sbin/partition-port-guard.sh
cp "$REPO_ROOT/host/reapply-all-ports" /usr/local/sbin/partition-reapply-all-ports
cp "$REPO_ROOT/host/vm-enter" /usr/local/sbin/partition-vm-enter
cp "$REPO_ROOT/host/vm-shell" /usr/local/sbin/partition-vm-shell

chown root:root /usr/local/sbin/partition-*
chmod 700 /usr/local/sbin/partition-net-guard.sh /usr/local/sbin/partition-port-guard.sh \
    /usr/local/sbin/partition-reapply-all-ports /usr/local/sbin/partition-vm-enter
chmod 755 /usr/local/sbin/partition-vm-shell

grep -qxF "/usr/local/sbin/partition-vm-shell" /etc/shells || echo "/usr/local/sbin/partition-vm-shell" >> /etc/shells

cp "$REPO_ROOT/host/sudoers-vm" /etc/sudoers.d/server-partition-vm
chown root:root /etc/sudoers.d/server-partition-vm
chmod 440 /etc/sudoers.d/server-partition-vm
visudo -cf /etc/sudoers.d/server-partition-vm

cp "$REPO_ROOT/host/99-server-partition.conf" /etc/ssh/sshd_config.d/99-server-partition.conf
chown root:root /etc/ssh/sshd_config.d/99-server-partition.conf
chmod 644 /etc/ssh/sshd_config.d/99-server-partition.conf
sshd -t
systemctl reload ssh

echo "[4/7] Deploying Python Control Plane & White 3D Portal UI..."
cp "$REPO_ROOT/backend/"*.py "$REPO_ROOT/backend/requirements.txt" /opt/server-partition/backend/
cp "$REPO_ROOT/frontend/"* /opt/server-partition/frontend/

if [ ! -x /opt/server-partition/venv/bin/uvicorn ]; then
    python3 -m venv /opt/server-partition/venv
fi
/opt/server-partition/venv/bin/pip install -q --upgrade pip
/opt/server-partition/venv/bin/pip install -q -r /opt/server-partition/backend/requirements.txt

echo "[5/7] Enabling systemd services..."
cp "$REPO_ROOT/host/net-guard.service" /etc/systemd/system/partition-net-guard.service
cp "$REPO_ROOT/host/control-plane.service" /etc/systemd/system/server-partition.service
systemctl daemon-reload
systemctl enable --now partition-net-guard.service
systemctl enable server-partition.service
systemctl restart server-partition.service

echo "[6/7] Installing Apache2 reverse-proxy route snippet (if Apache2 is present)..."
if [ -d /etc/apache2/conf-available ]; then
    cp "$REPO_ROOT/host/apache-routes.conf" /etc/apache2/conf-available/server-partition-routes.conf
    a2enmod proxy proxy_http proxy_wstunnel rewrite headers >/dev/null 2>&1 || true
    echo "Include /etc/apache2/conf-available/server-partition-routes.conf inside your <VirtualHost> and reload apache2."
fi

echo "[7/7] Verifying control plane service..."
sleep 2
systemctl is-active server-partition.service
echo "Installation complete! Open http://127.0.0.1:8095/vm/ or https://${SERVER_DOMAIN:-your-domain.com}/vm/"
