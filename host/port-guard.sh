#!/bin/bash
# Apply strict dedicated-port firewall inside a container's network namespace.
# Usage: partition-port-guard.sh <container_name> "<comma_separated_ports_or_colon_ranges>"
# Example: partition-port-guard.sh vm_a1b2c3 "20100:20109,20500"
set -e

CONTAINER="$1"
PORT_SPECS="$2"

if [ -z "$CONTAINER" ]; then
    echo "Usage: $0 <container_name> <port_specs>" >&2
    exit 1
fi

PID=$(docker inspect -f '{{.State.Pid}}' "$CONTAINER" 2>/dev/null || echo "")
if [ -z "$PID" ] || [ "$PID" = "0" ]; then
    exit 0
fi

# Configure INPUT inside container's netns: only dedicated ports allowed on eth0
nsenter -t "$PID" -n iptables -F INPUT
nsenter -t "$PID" -n iptables -A INPUT -i lo -j ACCEPT
nsenter -t "$PID" -n iptables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
nsenter -t "$PID" -n iptables -A INPUT -p icmp -j ACCEPT

if [ -n "$PORT_SPECS" ]; then
    IFS=',' read -ra SPECS <<< "$PORT_SPECS"
    for spec in "${SPECS[@]}"; do
        spec=$(echo "$spec" | tr -d ' ')
        [ -z "$spec" ] && continue
        nsenter -t "$PID" -n iptables -A INPUT -p tcp --dport "$spec" -j ACCEPT
        nsenter -t "$PID" -n iptables -A INPUT -p udp --dport "$spec" -j ACCEPT
    done
fi

nsenter -t "$PID" -n iptables -A INPUT -j REJECT --reject-with icmp-port-unreachable
