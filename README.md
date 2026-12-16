# Server Separation Guideline & Multi-Tenant VM Control Plane

A complete, self-hosted, open-source **Multi-Tenant Server Partitioning & Isolation Platform** for Ubuntu Linux servers.

Divide a single personal or team Linux server into **isolated Ubuntu 24.04 virtual partitions (VMs)** so team members can connect to the **exact same server IP (SSH / SFTP)** and **same Web Terminal (`/ubuntu/`)** using their own username & password—landing strictly inside their own private environment without ever seeing the host Super Admin's files, databases, or internal services.

---

## Key Features

- **Same-IP Smart Login Routing (SSH, SFTP & Web Terminal)**:
  - Team members log in via `ssh user@YOUR_SERVER_IP`, SFTP/WinSCP, or `https://your-domain.com/ubuntu/` (`ttyd`) and are transparently routed straight into their isolated Ubuntu 24.04 container.
  - The Super Admin account continues logging into the real host OS normally.
- **Mandatory Hard Storage Partition + Optional CPU/RAM Limits**:
  - Every separated partition gets a mandatory **hard-quota ext4 loop disk** (e.g. `10 GB`), preventing any user from filling up the host drive.
  - **CPU & RAM** limits are optional: allocate **Full Host CPU & RAM** or apply custom vCPU / RAM MB caps.
- **Interactive Free-Port Picker & Strict Port Lock**:
  - Live port scanner automatically excludes all occupied host ports and all ports already assigned to other partitions.
  - Pick any set of free ports (e.g., 5 ports) with 1 click. Enforced at both Docker publishing and inside the container's network namespace (`nsenter` iptables without `CAP_NET_ADMIN`).
- **Two Network / Tunnel Modes (Switchable Live)**:
  - **Shared Super-Admin Tunnel**: Exposes the tenant's dedicated ports over your domain's HTTPS/WebSocket tunnel (`/u/<username>/` and `/vm-app/<username>/<port>/`) while keeping files 100% private and ports restricted.
  - **Fully Separate Mode**: Disables shared tunnel access; tenant configures their own `cloudflared` or custom domain inside their VM.
- **Auto-Expiry Watchdog, 1-Click Renew & Instant Resource Reclaim**:
  - Set an expiry duration or custom date per partition. When expired, the container auto-stops and SSH/Web/Tunnel access is blocked while preserving files.
  - **Renew** restores full access immediately with files intact.
  - **Delete** erases the partition and immediately reclaims **100% of storage, compute, and dedicated ports** back into the Super Admin's free pool.
- **Self-Service Onboarding Invite Links**:
  - Generate cryptographic one-time links (`/vm/invite/<token>`) showing the user's assigned ports, storage quota, and expiry so they choose their own username & password.
- **Built-in Super Admin File Explorer & Root Exec**:
  - Browse, view, edit, upload, download (`.zip`), or delete any partition's files right from the web portal.
- **Porcelain White 3D Interactive UI**:
  - Clean light architectural interface with a live interactive 3D wireframe technological canvas (`tech3d.js`) and 3D perspective tilt cards.

---

## Architecture Overview

```mermaid
flowchart LR
    U[Tenant SSH / SFTP / Web Terminal] -->|Port 22 or /ubuntu/| R[partition-vm-shell + partition-vm-enter]
    R -->|Validates SUDO_USER & Expiry| C[Isolated Ubuntu 24.04 Container]
    C -->|Mount /home| D[Hard-Quota ext4 Loop Disk]
    C -->|nsenter iptables| P[Dedicated Allowed Ports Only]
    A[Super Admin Browser /vm/] -->|Reverse Proxy| API[FastAPI Control Plane :8095]
    API -->|Manage Lifecycle & Files| C
    API -->|Shared Tunnel /u/ & /vm-app/| P
```

---

## Quick Start

For full step-by-step instructions (including Apache2, Nginx, Cloudflare Tunnel, and `ttyd` Web Terminal setup), read **[docs/SETUP_GUIDELINE.md](docs/SETUP_GUIDELINE.md)**.

```bash
# 1. Clone this repository on your Ubuntu 22.04 / 24.04 server
git clone https://github.com/rahat300809/Server_Separation_Guideline.git
cd Server_Separation_Guideline

# 2. Create your server configuration (NEVER commit your private config.env)
sudo mkdir -p /etc/server-partition
sudo cp config.env.example /etc/server-partition/config.env
sudo nano /etc/server-partition/config.env

# 3. Run the automated installer
sudo bash host/install.sh
```

After installation, wire the reverse proxy snippet (`host/apache-routes.conf` or the Nginx config in `docs/SETUP_GUIDELINE.md`) and open:
- **Super Admin Portal**: `https://your-domain.com/vm/` (sign in with your Linux `SUPER_ADMIN_USER` & password)

---

## Security & Privacy Notice

- This repository contains **zero hardcoded credentials, IPs, private domains, or `.env` secrets**.
- All runtime state (`/etc/server-partition/state.json`), configuration (`/etc/server-partition/config.env`), and tenant disks (`/srv/partition-vms/`) stay strictly on your local server outside the Git repository.
- Tenant containers run with `--cap-drop ALL` (no `CAP_NET_ADMIN` or `CAP_SYS_ADMIN`), `enable_icc=false` (no inter-VM lateral scanning), and host `INPUT` + `DOCKER-USER` firewall rules blocking access to host localhost/LAN services.

## License

MIT License — see [LICENSE](LICENSE).
