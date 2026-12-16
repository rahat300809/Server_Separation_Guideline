#!/bin/bash
set -e

BRIDGE_NAME="br-partition"
NET_NAME="partition_net"
SUBNET="172.29.0.0/16"
GATEWAY="172.29.0.1"

# 1. Ensure isolated Docker bridge network exists with ICC disabled
if ! docker network inspect "$NET_NAME" >/dev/null 2>&1; then
    docker network create \
        --driver bridge \
        --subnet "$SUBNET" \
        --gateway "$GATEWAY" \
        -o "com.docker.network.bridge.name=$BRIDGE_NAME" \
        -o "com.docker.network.bridge.enable_icc=false" \
        "$NET_NAME"
fi

# 2. Host INPUT protection from VM bridge (blocks VMs from probing host services)
iptables -N PARTITION_HOST_IN 2>/dev/null || true
iptables -F PARTITION_HOST_IN
iptables -A PARTITION_HOST_IN -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A PARTITION_HOST_IN -j DROP

while iptables -D INPUT -i "$BRIDGE_NAME" -j PARTITION_HOST_IN 2>/dev/null; do :; done
iptables -I INPUT 1 -i "$BRIDGE_NAME" -j PARTITION_HOST_IN

# 3. Forward / Lateral LAN protection in DOCKER-USER (blocks VMs from probing 192.168.x.x, Tailscale, other bridges)
iptables -N PARTITION_FWD_GUARD 2>/dev/null || true
iptables -F PARTITION_FWD_GUARD
iptables -A PARTITION_FWD_GUARD -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
iptables -A PARTITION_FWD_GUARD -d 192.168.0.0/16 -j DROP
iptables -A PARTITION_FWD_GUARD -d 10.0.0.0/8 -j DROP
iptables -A PARTITION_FWD_GUARD -d 172.16.0.0/12 -j DROP
iptables -A PARTITION_FWD_GUARD -d 100.64.0.0/10 -j DROP
iptables -A PARTITION_FWD_GUARD -d 127.0.0.0/8 -j DROP
iptables -A PARTITION_FWD_GUARD -d 169.254.0.0/16 -j DROP
iptables -A PARTITION_FWD_GUARD -j RETURN

iptables -N DOCKER-USER 2>/dev/null || true
while iptables -D DOCKER-USER -i "$BRIDGE_NAME" -j PARTITION_FWD_GUARD 2>/dev/null; do :; done
iptables -I DOCKER-USER 1 -i "$BRIDGE_NAME" -j PARTITION_FWD_GUARD

# 4. Remount loop disks if needed (after host reboot) and reapply per-VM port guards
if [ -d /srv/partition-vms ]; then
    for vm_dir in /srv/partition-vms/*; do
        [ -d "$vm_dir" ] || continue
        if [ -f "$vm_dir/disk.img" ] && [ -d "$vm_dir/home" ]; then
            if ! mountpoint -q "$vm_dir/home"; then
                mount -o loop "$vm_dir/disk.img" "$vm_dir/home" || true
            fi
        fi
    done
fi

if [ -x /usr/local/sbin/partition-reapply-all-ports ]; then
    /usr/local/sbin/partition-reapply-all-ports || true
fi

echo "Server Partition network & storage guards active."
