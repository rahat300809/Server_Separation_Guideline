#!/bin/bash
# Isolated VM Partition Login Banner
if [ -f /etc/partition-info.env ]; then
    # shellcheck disable=SC1091
    source /etc/partition-info.env
    echo ""
    echo "=================================================================="
    echo "  ${BRAND_NAME:-Server Partition Cloud}  |  Instance: ${VM_NAME:-vm}"
    echo "=================================================================="
    echo "  User            : ${VM_USERNAME:-$(whoami)}"
    echo "  Storage Quota   : ${VM_DISK_GB:-10} GB (Isolated Private Disk)"
    if [ "${VM_HARDWARE_MODE}" = "full" ]; then
        echo "  CPU & RAM Mode  : Full Host CPU & RAM (Unrestricted Compute)"
    else
        echo "  CPU & RAM Mode  : Custom Limit (${VM_CPUS:-Full} vCPU | ${VM_RAM_MB:-Full} MB RAM)"
    fi
    echo "  Dedicated Ports : ${VM_PORTS_DISPLAY:-None}"
    echo "  Access Expiry   : ${VM_EXPIRES_DISPLAY:-Never (Unlimited)}"
    if [ "${VM_TUNNEL_MODE}" = "shared" ]; then
        echo "  Tunnel Mode     : Shared Super-Admin Tunnel (Active)"
        echo "  Primary Web URL : https://${SERVER_DOMAIN:-your-domain.com}/u/${VM_USERNAME}/  -> Port ${VM_PRIMARY_PORT}"
        echo "  Any Port URL    : https://${SERVER_DOMAIN:-your-domain.com}/vm-app/${VM_USERNAME}/<PORT>/"
    else
        echo "  Tunnel Mode     : Fully Separate (Self-Managed)"
        echo "  Note            : Shared tunnel disabled. Configure 'cloudflared' or"
        echo "                    use LAN IP ${SERVER_LAN_IP:-YOUR_SERVER_IP}:<DEDICATED_PORT>."
    fi
    echo "  Rule            : Only your Dedicated Ports above are reachable."
    echo "=================================================================="
    echo ""
fi
