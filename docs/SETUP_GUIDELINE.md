# Complete Server Separation Setup Guideline

This guide walks you through setting up the **Multi-Tenant Server Partition Control Plane** on any Ubuntu 22.04 / 24.04 LTS server from scratch.

---

## 1. Prerequisites

Ensure your server has:
- **OS**: Ubuntu 22.04 LTS or Ubuntu 24.04 LTS (`x86_64` or `arm64`)
- **Docker Engine** installed and running (`sudo apt install docker.io` or official Docker CE)
- **OpenSSH Server** (`ssh.service`)
- **Python 3.10+** (`python3`, `python3-venv`)
- **Reverse Proxy**: Apache2 or Nginx
- *(Optional)* **Cloudflare Tunnel (`cloudflared`)** for public HTTPS without opening router ports
- *(Optional)* **`ttyd`** for browser-based Web Terminal login at `/ubuntu/`

---

## 2. Configure Your Server Variables

Clone the repository and create `/etc/server-partition/config.env` from `config.env.example`:

```bash
git clone https://github.com/rahat300809/Server_Separation_Guideline.git
cd Server_Separation_Guideline

sudo mkdir -p /etc/server-partition
sudo cp config.env.example /etc/server-partition/config.env
sudo chmod 600 /etc/server-partition/config.env
sudo nano /etc/server-partition/config.env
```

Edit the values to match your own server:
```env
SUPER_ADMIN_USER=your_linux_sudo_user
SERVER_LAN_IP=192.168.1.100
SERVER_DOMAIN=your-domain.com
BRAND_NAME=My Cloud Server
BRAND_TAGLINE=Multi-Tenant Server Isolation Control Plane
PORT_RANGE_MIN=10000
PORT_RANGE_MAX=44999
```

> **Important**: `SUPER_ADMIN_USER` must be your real Linux username on the host. The web portal verifies your password directly against `/etc/shadow` using `libcrypt`, so you never have to store a plaintext admin password anywhere.

---

## 3. Run the Installer

```bash
sudo bash host/install.sh
```

What the installer automatically sets up:
1. Installs `acl` (`setfacl`) and `python3-venv`.
2. Builds the base isolated Ubuntu 24.04 VM image (`server-partition/ubuntu-vm:24.04`).
3. Creates the `vmusers` Linux group and installs `/usr/local/sbin/partition-vm-shell` & `/usr/local/sbin/partition-vm-enter`.
4. Configures `/etc/ssh/sshd_config.d/99-server-partition.conf` (`Match Group vmusers` with `ForceCommand`, disabling host TCP/X11/agent forwarding).
5. Configures `/etc/sudoers.d/server-partition-vm` with strict least-privilege execution (`NOPASSWD:SETENV: /usr/local/sbin/partition-vm-enter`).
6. Creates the isolated Docker bridge `partition_net` (`172.29.0.0/16`, `enable_icc=false`) and applies `INPUT` + `DOCKER-USER` iptables rules via `partition-net-guard.service` (persisted across reboots).
7. Starts `server-partition.service` on `127.0.0.1:8095`.

---

## 4. Wire Your Reverse Proxy

### Option A: Apache2

Enable required modules and include the generated route snippet inside your `<VirtualHost *:80>` (and/or `*:443`):

```bash
sudo a2enmod proxy proxy_http proxy_wstunnel rewrite headers
```

Inside `/etc/apache2/sites-available/000-default.conf` (before `</VirtualHost>`):
```apache
ProxyPreserveHost On
ProxyRequests Off
Include /etc/apache2/conf-available/server-partition-routes.conf
```

Test and reload Apache2:
```bash
sudo apache2ctl configtest
sudo systemctl reload apache2
```

### Option B: Nginx

Add these `location` blocks inside your `server { ... }` block:
```nginx
location /vm {
    proxy_pass http://127.0.0.1:8095;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
}

location /u/ {
    proxy_pass http://127.0.0.1:8095;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
}

location /vm-app/ {
    proxy_pass http://127.0.0.1:8095;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
}
```

---

## 5. Optional: Browser Web Terminal (`/ubuntu/`) via `ttyd`

If you want both Super Admin and tenant users to log in directly from a web browser at `https://your-domain.com/ubuntu/`:

1. Install `ttyd` binary to `/usr/local/bin/ttyd`.
2. Create `/etc/systemd/system/ttyd.service`:
   ```ini
   [Unit]
   Description=ttyd Web Terminal
   After=network.target

   [Service]
   User=root
   ExecStart=/usr/local/bin/ttyd -W -b /ubuntu login
   Restart=always
   RestartSec=2s

   [Install]
   WantedBy=multi-user.target
   ```
3. Proxy `/ubuntu/` and `/ubuntu/ws` to `127.0.0.1:7681` in Apache/Nginx.
4. Because `ttyd` invokes `/bin/login`, typing a tenant's username & password automatically runs `/usr/local/sbin/partition-vm-shell` and drops them directly inside their isolated VM!

---

## 6. Optional: Cloudflare Tunnel (`cloudflared`)

Point your Cloudflare Zero Trust Tunnel public hostname (`your-domain.com`) to `http://localhost:80` (Apache/Nginx).
- Your Control Plane will be available at `https://your-domain.com/vm/`.
- Tenants in **Shared Tunnel Mode** automatically get public HTTPS + WebSocket access at:
  - `https://your-domain.com/u/<username>/` (routes to their first dedicated port)
  - `https://your-domain.com/vm-app/<username>/<port>/` (routes to any of their dedicated ports)
- Tenants in **Fully Separate Mode** get `403` on the shared tunnel and can run their own `cloudflared` tunnel inside their VM.

---

## 7. Daily Operations & Troubleshooting

- **Check service status**: `sudo systemctl status server-partition.service`
- **View live logs**: `sudo journalctl -u server-partition.service -f`
- **Verify network isolation rules**: `sudo iptables -L PARTITION_HOST_IN -n -v` and `sudo iptables -L PARTITION_FWD_GUARD -n -v`
- **Cloudflare Caching Tip**: The control plane already sends `Cloudflare-CDN-Cache-Control: no-store` on `/vm/` and `/vm/static/*`. If you have aggressive custom Cloudflare Page Rules, bypass cache for `/vm/*`, `/u/*`, and `/vm-app/*`.
