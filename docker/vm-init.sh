#!/bin/bash
set -e

if [ -f /etc/partition-info.env ]; then
    # shellcheck disable=SC1091
    source /etc/partition-info.env
fi

if [ -n "$VM_USERNAME" ]; then
    if ! id -u "$VM_USERNAME" >/dev/null 2>&1; then
        useradd -m -u 1000 -s /bin/bash "$VM_USERNAME"
    fi
    mkdir -p "/home/$VM_USERNAME"
    # Copy skeleton files if first boot on fresh ext4 disk
    if [ ! -f "/home/$VM_USERNAME/.bashrc" ]; then
        cp -a /etc/skel/. "/home/$VM_USERNAME/" 2>/dev/null || true
    fi
    chown "$VM_USERNAME:$VM_USERNAME" "/home/$VM_USERNAME"
    chown "$VM_USERNAME:$VM_USERNAME" "/home/$VM_USERNAME/.bashrc" "/home/$VM_USERNAME/.profile" 2>/dev/null || true
    chmod 750 "/home/$VM_USERNAME"

    # Allow tenant user to use sudo inside their own isolated container
    echo "$VM_USERNAME ALL=(ALL) NOPASSWD:ALL" > "/etc/sudoers.d/90-$VM_USERNAME"
    chmod 440 "/etc/sudoers.d/90-$VM_USERNAME"

    # Optional user autostart hook inside their isolated VM
    if [ -x "/home/$VM_USERNAME/.autostart.sh" ]; then
        su - "$VM_USERNAME" -c "/home/$VM_USERNAME/.autostart.sh &" || true
    fi
fi

trap 'exit 0' SIGTERM SIGINT
while true; do
    sleep 3600 &
    wait $!
done
