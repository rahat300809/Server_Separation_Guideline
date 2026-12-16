#!/bin/bash
# Isolated VM Partition Login Banner
if [ -f /etc/partition-info.env ]; then
    # shellcheck disable=SC1091
    source /etc/partition-info.env
    DISK_LIVE=$(df -h /home 2>/dev/null | awk 'NR==2 {print $3 " / " $2 " (" $5 " used)"}')
    RAM_LIVE=$(free -h 2>/dev/null | awk '/^Mem:/ {print $3 " / " $2}')
    CPU_LIVE=$(nproc 2>/dev/null || echo "?")
    echo ""
    echo "=================================================================="
    echo "  ${BRAND_NAME:-Server Partition Cloud}  |  Instance: ${VM_NAME:-vm}"
    echo "=================================================================="
    echo "  User            : ${VM_USERNAME:-$(whoami)}"
    echo "  Storage (/home) : ${DISK_LIVE:-${VM_DISK_GB:-10} GB} (Hard Quota)"
    if [ "${VM_HARDWARE_MODE}" = "full" ]; then
        echo "  Compute         : Full Host CPU (${CPU_LIVE} cores) & RAM (${RAM_LIVE})"
    else
        echo "  Compute         : ${CPU_LIVE} vCPU  |  RAM ${RAM_LIVE} (Limited)"
    fi
    echo "  Dedicated Ports : ${VM_PORTS_DISPLAY:-None}"
    echo "  Access Expiry   : ${VM_EXPIRES_DISPLAY:-Never (Unlimited)}"
    if [ "${VM_TUNNEL_MODE}" = "shared" ]; then
        echo "  Tunnel Mode     : Shared Tunnel (Active)"
        echo "  Primary Web URL : https://${SERVER_DOMAIN:-your-domain.com}/u/${VM_USERNAME}/  -> Port ${VM_PRIMARY_PORT}"
        echo "  Any Port URL    : https://${SERVER_DOMAIN:-your-domain.com}/vm-app/${VM_USERNAME}/<PORT>/"
    else
        echo "  Tunnel Mode     : Fully Separate (Self-Managed)"
    fi
    echo "=================================================================="
    echo ""
fi
