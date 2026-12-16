import ctypes
import ctypes.util
import fcntl
import hmac
import json
import os
import pwd
import re
import secrets
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

def _load_env_file(path: str = "/etc/server-partition/config.env"):
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except Exception:
        pass

_load_env_file()

STATE_DIR = "/etc/server-partition"
STATE_PATH = os.path.join(STATE_DIR, "state.json")
LOCK_PATH = os.path.join(STATE_DIR, "state.lock")
VMS_ROOT = "/srv/partition-vms"
VM_IMAGE = "server-partition/ubuntu-vm:24.04"
VM_NETWORK = "partition_net"
SUPER_ADMIN_USER = os.environ.get("SUPER_ADMIN_USER", "admin")
SERVER_LAN_IP = os.environ.get("SERVER_LAN_IP", "YOUR_SERVER_IP")
SERVER_DOMAIN = os.environ.get("SERVER_DOMAIN", "your-domain.com")
BRAND_NAME = os.environ.get("BRAND_NAME", "Server Partition Cloud")
BRAND_TAGLINE = os.environ.get("BRAND_TAGLINE", "Multi-Tenant Server Isolation Control Plane")
PORT_MIN = int(os.environ.get("PORT_RANGE_MIN", "10000"))
PORT_MAX = int(os.environ.get("PORT_RANGE_MAX", "44999"))
MAX_PORTS_PER_VM = 50

RESERVED_USERNAMES = {
    "root", SUPER_ADMIN_USER, "admin", "administrator", "ubuntu", "www-data", "sshd",
    "daemon", "bin", "sys", "sync", "games", "man", "lp", "mail", "news",
    "uucp", "proxy", "backup", "list", "irc", "_apt", "nobody", "mysql",
    "mosquitto", "lxd", "docker", "vmusers", "postgres", "redis",
    "nginx", "apache", "cloudflared", "tailscale", "git", "ftp", "test"
}


class StateLock:
    def __init__(self):
        os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
        self.fp = None

    def __enter__(self):
        self.fp = open(LOCK_PATH, "w")
        fcntl.flock(self.fp.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.fp:
            fcntl.flock(self.fp.fileno(), fcntl.LOCK_UN)
            self.fp.close()


def _load_state_unlocked() -> Dict[str, Any]:
    if not os.path.exists(STATE_PATH):
        return {
            "secret_key": secrets.token_hex(32),
            "vms": {},
            "invites": {},
        }
    with open(STATE_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    if "secret_key" not in data:
        data["secret_key"] = secrets.token_hex(32)
    data.setdefault("vms", {})
    data.setdefault("invites", {})
    return data


def _save_state_unlocked(state: Dict[str, Any]) -> None:
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    tmp_path = STATE_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, STATE_PATH)


def get_secret_key() -> str:
    with StateLock():
        state = _load_state_unlocked()
        _save_state_unlocked(state)
        return state["secret_key"]


def verify_linux_password(username: str, password: str) -> bool:
    """Verify Linux password directly against /etc/shadow using libcrypt (supports yescrypt $y$)."""
    if not username or not password:
        return False
    shadow_hash = None
    try:
        with open("/etc/shadow", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.strip().split(":")
                if len(parts) >= 2 and parts[0] == username:
                    shadow_hash = parts[1]
                    break
    except Exception:
        return False

    if not shadow_hash or shadow_hash.startswith(("!", "*")):
        return False

    libname = ctypes.util.find_library("crypt") or "libcrypt.so.1"
    for candidate in (libname, "libcrypt.so.1", "libcrypt.so.2"):
        try:
            libcrypt = ctypes.CDLL(candidate)
            libcrypt.crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
            libcrypt.crypt.restype = ctypes.c_char_p
            res = libcrypt.crypt(password.encode("utf-8"), shadow_hash.encode("utf-8"))
            if res:
                return hmac.compare_digest(res.decode("utf-8", errors="ignore"), shadow_hash)
        except Exception:
            continue
    return False


def verify_super_admin(username: str, password: str) -> bool:
    if username.strip() != SUPER_ADMIN_USER:
        return False
    return verify_linux_password(SUPER_ADMIN_USER, password)


def _compress_port_ranges(ports: List[int]) -> Tuple[List[str], List[str]]:
    """Convert sorted port list into Docker ['20100-20109', '20120'] and iptables ['20100:20109', '20120']."""
    if not ports:
        return [], []
    ports = sorted(set(ports))
    docker_ranges = []
    ipt_ranges = []
    start = prev = ports[0]
    for p in ports[1:]:
        if p == prev + 1:
            prev = p
        else:
            if start == prev:
                docker_ranges.append(f"{start}")
                ipt_ranges.append(f"{start}")
            else:
                docker_ranges.append(f"{start}-{prev}")
                ipt_ranges.append(f"{start}:{prev}")
            start = prev = p
    if start == prev:
        docker_ranges.append(f"{start}")
        ipt_ranges.append(f"{start}")
    else:
        docker_ranges.append(f"{start}-{prev}")
        ipt_ranges.append(f"{start}:{prev}")
    return docker_ranges, ipt_ranges


def _get_host_listening_ports() -> set:
    used = set()
    try:
        res = subprocess.run(["ss", "-tulnH"], capture_output=True, text=True, timeout=5)
        for line in res.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 5:
                local_addr = parts[4]
                port_str = local_addr.rsplit(":", 1)[-1]
                if port_str.isdigit():
                    used.add(int(port_str))
    except Exception:
        pass
    return used


def parse_and_validate_ports(
    port_spec: str, state: Dict[str, Any], exclude_vm_id: Optional[str] = None
) -> Dict[str, Any]:
    if not port_spec or not port_spec.strip():
        raise ValueError("Please specify at least one dedicated port or range (e.g. 20100-20109).")

    ports: List[int] = []
    tokens = [t.strip() for t in port_spec.replace(";", ",").split(",") if t.strip()]
    for tok in tokens:
        if "-" in tok:
            bounds = tok.split("-", 1)
            if len(bounds) != 2 or not bounds[0].strip().isdigit() or not bounds[1].strip().isdigit():
                raise ValueError(f"Invalid port range '{tok}'. Use format like 20100-20109.")
            lo, hi = int(bounds[0].strip()), int(bounds[1].strip())
            if lo > hi:
                raise ValueError(f"Port range start {lo} cannot be greater than end {hi}.")
            if (hi - lo + 1) > MAX_PORTS_PER_VM:
                raise ValueError(f"Max {MAX_PORTS_PER_VM} dedicated ports allowed per VM partition.")
            ports.extend(range(lo, hi + 1))
        else:
            if not tok.isdigit():
                raise ValueError(f"Invalid port '{tok}'.")
            ports.append(int(tok))

    ports = sorted(set(ports))
    if not ports:
        raise ValueError("No valid ports provided.")
    if len(ports) > MAX_PORTS_PER_VM:
        raise ValueError(f"Max {MAX_PORTS_PER_VM} dedicated ports allowed per VM partition (got {len(ports)}).")

    for p in ports:
        if p < PORT_MIN or p > PORT_MAX:
            raise ValueError(f"Port {p} is out of allowed tenant range ({PORT_MIN}–{PORT_MAX}).")

    # Check collisions with other VMs
    other_vm_ports = {}
    own_existing_ports = set()
    for vid, vm in state.get("vms", {}).items():
        if vid == exclude_vm_id:
            own_existing_ports.update(vm.get("ports", []))
            continue
        for p in vm.get("ports", []):
            other_vm_ports[p] = vm.get("name") or vid

    for p in ports:
        if p in other_vm_ports:
            raise ValueError(f"Port {p} is already dedicated to partition '{other_vm_ports[p]}'.")

    # Check collisions with host non-VM services
    host_used = _get_host_listening_ports() - own_existing_ports
    for p in ports:
        if p in host_used:
            raise ValueError(f"Port {p} is currently in use by an active host service.")

    docker_ranges, ipt_ranges = _compress_port_ranges(ports)
    return {
        "ports": ports,
        "primary_port": ports[0],
        "docker_ranges": docker_ranges,
        "port_specs_iptables": ",".join(ipt_ranges),
        "ports_display": ", ".join(docker_ranges),
    }


def get_free_ports(
    count: int = 200,
    start_port: int = 10000,
    exclude_vm_id: Optional[str] = None,
    search: Optional[str] = None,
) -> Dict[str, Any]:
    """Return guaranteed-free ports excluding ALL host listening ports and ALL allocated VM ports."""
    with StateLock():
        state = _load_state_unlocked()

    allocated = set()
    for vid, vm in state.get("vms", {}).items():
        if vid == exclude_vm_id:
            continue
        allocated.update(vm.get("ports", []))

    host_listening = _get_host_listening_ports()
    unavailable = {x for x in (allocated | host_listening) if PORT_MIN <= x <= PORT_MAX}
    total_free_count = (PORT_MAX - PORT_MIN + 1) - len(unavailable)

    q = (search or "").strip()
    free_list: List[int] = []

    if q and q.isdigit():
        # If user typed a full port >= PORT_MIN, jump directly around it; otherwise match prefix
        if len(q) >= 5 and PORT_MIN <= int(q) <= PORT_MAX:
            p = int(q)
            while p <= PORT_MAX and len(free_list) < count:
                if p not in unavailable:
                    free_list.append(p)
                p += 1
        else:
            for p in range(PORT_MIN, PORT_MAX + 1):
                if p not in unavailable and str(p).startswith(q):
                    free_list.append(p)
                    if len(free_list) >= count:
                        break
    else:
        p = max(PORT_MIN, min(PORT_MAX, int(start_port)))
        while p <= PORT_MAX and len(free_list) < count:
            if p not in unavailable:
                free_list.append(p)
            p += 1

    next_start = (free_list[-1] + 1) if free_list and free_list[-1] < PORT_MAX else PORT_MIN
    return {
        "free_ports": free_list,
        "total_free_count": total_free_count,
        "allocated_count": len(allocated),
        "host_occupied_count": len([x for x in host_listening if PORT_MIN <= x <= PORT_MAX]),
        "range_min": PORT_MIN,
        "range_max": PORT_MAX,
        "next_start": next_start,
    }


def is_vm_expired(vm: Dict[str, Any], now_ts: Optional[int] = None) -> bool:
    exp = vm.get("expires_at")
    if not exp:
        return False
    now = int(time.time()) if now_ts is None else now_ts
    return now >= int(exp)


def suggest_next_port_range(count: int = 5) -> str:
    info = get_free_ports(count=count, start_port=20100)
    ports = info["free_ports"]
    if not ports:
        return "25000-25004"
    dr, _ = _compress_port_ranges(ports)
    return ", ".join(dr)


def validate_tenant_username(username: str, state: Dict[str, Any], allow_vm_id: Optional[str] = None) -> str:
    uname = (username or "").strip().lower()
    if not re.match(r"^[a-z][a-z0-9_]{2,19}$", uname):
        raise ValueError(
            "Username must be 3–20 characters, start with a lowercase letter, and use only a-z, 0-9, or _."
        )
    if uname in RESERVED_USERNAMES:
        raise ValueError(f"Username '{uname}' is reserved by the system.")

    for vid, vm in state.get("vms", {}).items():
        if vid != allow_vm_id and vm.get("username") == uname:
            raise ValueError(f"Username '{uname}' is already assigned to another partition.")

    # Check if host /etc/passwd already has a non-vmusers user with this name
    try:
        pw = pwd.getpwnam(uname)
        # Only permitted if this is the existing user of allow_vm_id
        existing_vm = state.get("vms", {}).get(allow_vm_id or "")
        if not existing_vm or existing_vm.get("username") != uname:
            raise ValueError(f"Username '{uname}' already exists on the host OS.")
    except KeyError:
        pass

    return uname


def _ensure_host_group_and_shell():
    res = subprocess.run(["getent", "group", "vmusers"], capture_output=True)
    if res.returncode != 0:
        subprocess.run(["groupadd", "vmusers"], check=True)
    # Register /usr/local/sbin/partition-vm-shell in /etc/shells
    shells_path = "/etc/shells"
    shell_bin = "/usr/local/sbin/partition-vm-shell"
    with open(shells_path, "r", encoding="utf-8") as f:
        lines = [ln.strip() for ln in f.readlines()]
    if shell_bin not in lines:
        with open(shells_path, "a", encoding="utf-8") as f:
            f.write(f"\n{shell_bin}\n")


def _write_vm_env_file(vm: Dict[str, Any]) -> str:
    vm_dir = os.path.join(VMS_ROOT, vm["id"])
    os.makedirs(vm_dir, exist_ok=True)
    env_path = os.path.join(vm_dir, "partition-info.env")
    hw_mode = vm.get("hardware_mode", "full")
    exp = vm.get("expires_at")
    exp_str = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(exp)) if exp else "Never (Unlimited)"
    lines = [
        f'VM_ID="{vm["id"]}"',
        f'VM_NAME="{vm["name"]}"',
        f'VM_USERNAME="{vm.get("username") or ""}"',
        f'VM_HARDWARE_MODE="{hw_mode}"',
        f'VM_CPUS="{vm.get("cpus") if vm.get("cpus") is not None else "Full"}"',
        f'VM_RAM_MB="{vm.get("ram_mb") if vm.get("ram_mb") is not None else "Full"}"',
        f'VM_DISK_GB="{vm.get("disk_gb")}"',
        f'VM_TUNNEL_MODE="{vm["tunnel_mode"]}"',
        f'VM_PORTS_DISPLAY="{vm["ports_display"]}"',
        f'VM_PRIMARY_PORT="{vm["primary_port"]}"',
        f'VM_EXPIRES_DISPLAY="{exp_str}"',
        f'BRAND_NAME="{BRAND_NAME}"',
        f'SERVER_DOMAIN="{SERVER_DOMAIN}"',
        f'SERVER_LAN_IP="{SERVER_LAN_IP}"',
    ]
    with open(env_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return env_path


def _ensure_vm_disk_mounted(vm_id: str, disk_gb: Optional[int]) -> str:
    vm_dir = os.path.join(VMS_ROOT, vm_id)
    home_mnt = os.path.join(vm_dir, "home")
    disk_img = os.path.join(vm_dir, "disk.img")
    os.makedirs(home_mnt, exist_ok=True)

    # Create & mount loop ext4 image ONLY when a numeric disk_gb quota is configured (or already exists)
    if disk_gb is not None:
        if not os.path.exists(disk_img):
            subprocess.run(["truncate", "-s", f"{disk_gb}G", disk_img], check=True)
            subprocess.run(["mkfs.ext4", "-F", "-m", "0", "-q", disk_img], check=True)

    if os.path.exists(disk_img):
        mp = subprocess.run(["mountpoint", "-q", home_mnt])
        if mp.returncode != 0:
            subprocess.run(["mount", "-o", "loop", disk_img, home_mnt], check=True)

    # Grant Super Admin full ACL traversal & file access on host
    subprocess.run(
        ["setfacl", "-R", "-m", f"u:{SUPER_ADMIN_USER}:rwx", "-d", "-m", f"u:{SUPER_ADMIN_USER}:rwx", home_mnt],
        check=False,
    )
    subprocess.run(["setfacl", "-m", f"u:{SUPER_ADMIN_USER}:rwx", VMS_ROOT, vm_dir], check=False)
    return home_mnt


def _configure_host_jump_user(username: str, password: Optional[str] = None):
    _ensure_host_group_and_shell()
    os.makedirs("/var/lib/server-partition/empty", mode=0o755, exist_ok=True)
    hush_path = "/var/lib/server-partition/empty/.hushlogin"
    if not os.path.exists(hush_path):
        open(hush_path, "w").close()
        os.chmod(hush_path, 0o644)
    try:
        pwd.getpwnam(username)
        subprocess.run(
            [
                "usermod",
                "-d", "/var/lib/server-partition/empty",
                "-g", "vmusers",
                "-s", "/usr/local/sbin/partition-vm-shell",
                username,
            ],
            check=True,
        )
    except KeyError:
        subprocess.run(
            [
                "useradd",
                "-M",
                "-d", "/var/lib/server-partition/empty",
                "-g", "vmusers",
                "-s", "/usr/local/sbin/partition-vm-shell",
                username,
            ],
            check=True,
        )

    if password is not None:
        proc = subprocess.run(
            ["chpasswd"],
            input=f"{username}:{password}\n",
            text=True,
            capture_output=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Failed to set host password: {proc.stderr}")


def _start_or_recreate_container(vm: Dict[str, Any], password: Optional[str] = None):
    vm_id = vm["id"]
    username = vm["username"]
    container = vm["container_name"]

    home_mnt = _ensure_vm_disk_mounted(vm_id, vm["disk_gb"])
    env_path = _write_vm_env_file(vm)

    # Remove existing container if recreating
    subprocess.run(["docker", "rm", "-f", container], capture_output=True)

    hostname_slug = re.sub(r"[^a-z0-9-]", "-", vm["name"].lower()).strip("-") or f"vm-{vm_id}"
    cmd = [
        "docker", "run", "-d",
        "--name", container,
        "--hostname", hostname_slug[:32],
        "--restart", "unless-stopped",
        "--network", VM_NETWORK,
        "--dns", "1.1.1.1",
        "--dns", "8.8.8.8",
        "--pids-limit", "512",
        "--cap-drop", "ALL",
        "--cap-add", "CHOWN",
        "--cap-add", "DAC_OVERRIDE",
        "--cap-add", "FOWNER",
        "--cap-add", "FSETID",
        "--cap-add", "KILL",
        "--cap-add", "SETGID",
        "--cap-add", "SETUID",
        "--cap-add", "SETPCAP",
        "--cap-add", "NET_BIND_SERVICE",
        "--cap-add", "NET_RAW",
        "--cap-add", "SYS_CHROOT",
        "--cap-add", "AUDIT_WRITE",
        "--sysctl", "net.ipv4.ip_local_port_range=45000 65535",
        "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=256m",
        "--tmpfs", "/var/tmp:rw,exec,nosuid,nodev,size=256m",
        "-v", f"{home_mnt}:/home:rw",
        "-v", f"{env_path}:/etc/partition-info.env:ro",
    ]

    for proc_file in ("cpuinfo", "diskstats", "meminfo", "stat", "swaps", "uptime"):
        lxcfs_src = f"/var/lib/lxcfs/proc/{proc_file}"
        if os.path.exists(lxcfs_src):
            cmd.extend(["-v", f"{lxcfs_src}:/proc/{proc_file}:ro"])

    if vm.get("hardware_mode", "limited") != "full":
        if vm.get("cpus") is not None:
            cmd.extend(["--cpus", str(vm["cpus"])])
            host_cores = os.cpu_count() or 1
            pin_count = max(1, min(host_cores, int(-(-float(vm["cpus"]) // 1))))
            if pin_count < host_cores:
                cmd.extend(["--cpuset-cpus", f"0-{pin_count - 1}"])
        if vm.get("ram_mb") is not None:
            cmd.extend(["--memory", f"{vm['ram_mb']}m", "--memory-swap", f"{vm['ram_mb']}m"])

    for dr in vm["docker_ranges"]:
        cmd.extend(["-p", f"{dr}:{dr}/tcp"])
        cmd.extend(["-p", f"{dr}:{dr}/udp"])

    cmd.append(VM_IMAGE)

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Container launch failed: {res.stderr.strip()}")

    # Wait briefly for vm-init.sh to create user inside container
    for _ in range(25):
        chk = subprocess.run(["docker", "exec", container, "id", "-u", username], capture_output=True)
        if chk.returncode == 0:
            break
        time.sleep(0.2)

    if password is not None:
        subprocess.run(
            ["docker", "exec", "-i", container, "chpasswd"],
            input=f"{username}:{password}\n",
            text=True,
            check=False,
        )

    # Apply strict dedicated-port firewall inside container's network namespace
    subprocess.run(
        ["/usr/local/sbin/partition-port-guard.sh", container, vm["port_specs_iptables"]],
        check=True,
    )

    # Re-apply Super Admin ACL on /home/<username>
    user_home_host = os.path.join(home_mnt, username)
    if os.path.exists(user_home_host):
        subprocess.run(
            ["setfacl", "-R", "-m", f"u:{SUPER_ADMIN_USER}:rwx", "-d", "-m", f"u:{SUPER_ADMIN_USER}:rwx", user_home_host],
            check=False,
        )


def create_partition(
    name: str,
    disk_gb: int,
    port_spec: str,
    tunnel_mode: str,
    hardware_mode: str = "full",
    cpus: Optional[float] = None,
    ram_mb: Optional[int] = None,
    expires_at: Optional[int] = None,
    expiry_days: Optional[int] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Partition name / label is required.")
    if disk_gb is None or int(disk_gb) < 1 or int(disk_gb) > 150:
        raise ValueError("Mandatory Storage Limit must be between 1 GB and 150 GB.")
    if hardware_mode not in ("full", "limited"):
        raise ValueError("Compute mode must be 'full' or 'limited'.")
    if tunnel_mode not in ("shared", "separate"):
        raise ValueError("Tunnel mode must be 'shared' or 'separate'.")

    final_cpus = None
    final_ram = None
    if hardware_mode == "limited":
        if cpus is not None:
            if cpus < 0.25 or cpus > 4.0:
                raise ValueError("CPU allocation must be between 0.25 and 4.0 vCPUs.")
            final_cpus = round(float(cpus), 2)
        if ram_mb is not None:
            if ram_mb < 256 or ram_mb > 6144:
                raise ValueError("RAM allocation must be between 256 MB and 6144 MB.")
            final_ram = int(ram_mb)

    now_ts = int(time.time())
    final_expires_at = None
    if expires_at is not None:
        final_expires_at = int(expires_at)
    elif expiry_days is not None and int(expiry_days) > 0:
        final_expires_at = now_ts + int(expiry_days) * 86400

    with StateLock():
        state = _load_state_unlocked()
        port_info = parse_and_validate_ports(port_spec, state)

        vm_id = secrets.token_hex(4)
        while vm_id in state["vms"]:
            vm_id = secrets.token_hex(4)

        uname = None
        if username and username.strip():
            uname = validate_tenant_username(username, state)
            if not password or len(password) < 4:
                raise ValueError("Password must be at least 4 characters when setting credentials directly.")

        vm = {
            "id": vm_id,
            "name": clean_name,
            "username": uname,
            "container_name": f"vm_{vm_id}",
            "hardware_mode": hardware_mode,
            "cpus": final_cpus,
            "ram_mb": final_ram,
            "disk_gb": int(disk_gb),
            "tunnel_mode": tunnel_mode,
            "ports": port_info["ports"],
            "primary_port": port_info["primary_port"],
            "docker_ranges": port_info["docker_ranges"],
            "port_specs_iptables": port_info["port_specs_iptables"],
            "ports_display": port_info["ports_display"],
            "provisioned": bool(uname),
            "admin_stopped": False,
            "expires_at": final_expires_at,
            "expired": False,
            "created_at": now_ts,
            "invite_token": None,
        }

        if uname:
            _configure_host_jump_user(uname, password)
            _start_or_recreate_container(vm, password=password)
        else:
            token = secrets.token_urlsafe(24)
            vm["invite_token"] = token
            state["invites"][token] = {
                "token": token,
                "vm_id": vm_id,
                "mode": "initial_setup",
                "created_at": now_ts,
                "claimed": False,
            }

        state["vms"][vm_id] = vm
        _save_state_unlocked(state)
        return enrich_single_vm(vm)


def generate_invite_link_token(vm_id: str) -> Dict[str, Any]:
    with StateLock():
        state = _load_state_unlocked()
        vm = state["vms"].get(vm_id)
        if not vm:
            raise ValueError("VM partition not found.")

        # Invalidate old unclaimed token for this VM
        old_tok = vm.get("invite_token")
        if old_tok and old_tok in state["invites"]:
            del state["invites"][old_tok]

        token = secrets.token_urlsafe(24)
        mode = "password_reset" if vm.get("provisioned") and vm.get("username") else "initial_setup"
        vm["invite_token"] = token
        state["invites"][token] = {
            "token": token,
            "vm_id": vm_id,
            "mode": mode,
            "created_at": int(time.time()),
            "claimed": False,
        }
        _save_state_unlocked(state)
        return {"token": token, "vm_id": vm_id, "mode": mode}


def get_invite_details(token: str) -> Dict[str, Any]:
    with StateLock():
        state = _load_state_unlocked()
        inv = state["invites"].get(token)
        if not inv or inv.get("claimed"):
            raise ValueError("This invite link is invalid or has already been used.")
        vm = state["vms"].get(inv["vm_id"])
        if not vm:
            raise ValueError("Associated VM partition no longer exists.")
        return {
            "token": token,
            "mode": inv["mode"],
            "vm_id": vm["id"],
            "name": vm["name"],
            "existing_username": vm.get("username"),
            "hardware_mode": vm.get("hardware_mode", "full"),
            "cpus": vm.get("cpus"),
            "ram_mb": vm.get("ram_mb"),
            "disk_gb": vm.get("disk_gb"),
            "tunnel_mode": vm["tunnel_mode"],
            "ports": vm.get("ports", []),
            "ports_display": vm["ports_display"],
            "primary_port": vm["primary_port"],
            "expires_at": vm.get("expires_at"),
            "is_expired": is_vm_expired(vm),
        }


def claim_invite(token: str, username: str, password: str) -> Dict[str, Any]:
    if not password or len(password) < 4:
        raise ValueError("Password must be at least 4 characters long.")

    with StateLock():
        state = _load_state_unlocked()
        inv = state["invites"].get(token)
        if not inv or inv.get("claimed"):
            raise ValueError("This invite link is invalid or has already been claimed.")
        vm = state["vms"].get(inv["vm_id"])
        if not vm:
            raise ValueError("Associated VM partition no longer exists.")

        if is_vm_expired(vm):
            raise ValueError("This VM partition has expired. Ask Super Admin to renew access.")

        if vm.get("provisioned") and vm.get("username"):
            # Password reset for already provisioned VM: username stays locked to existing account
            uname = vm["username"]
            _configure_host_jump_user(uname, password)
            # Update password inside running or stopped container
            container = vm["container_name"]
            chk = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", container], capture_output=True, text=True)
            if chk.returncode == 0:
                if chk.stdout.strip() != "true":
                    _ensure_vm_disk_mounted(vm["id"], vm["disk_gb"])
                    subprocess.run(["docker", "start", container], check=False)
                    subprocess.run(["/usr/local/sbin/partition-port-guard.sh", container, vm["port_specs_iptables"]], check=False)
                subprocess.run(
                    ["docker", "exec", "-i", container, "chpasswd"],
                    input=f"{uname}:{password}\n",
                    text=True,
                    check=False,
                )
            else:
                _start_or_recreate_container(vm, password=password)
        else:
            uname = validate_tenant_username(username, state, allow_vm_id=vm["id"])
            vm["username"] = uname
            vm["provisioned"] = True
            vm["admin_stopped"] = False
            # Save state BEFORE container ready so login works immediately once claimed
            _configure_host_jump_user(uname, password)
            _start_or_recreate_container(vm, password=password)

        inv["claimed"] = True
        inv["claimed_at"] = int(time.time())
        vm["invite_token"] = None
        _save_state_unlocked(state)

        return {
            "vm_id": vm["id"],
            "name": vm["name"],
            "username": vm["username"],
            "ports": vm.get("ports", []),
            "ports_display": vm["ports_display"],
            "primary_port": vm["primary_port"],
            "tunnel_mode": vm["tunnel_mode"],
            "hardware_mode": vm.get("hardware_mode", "full"),
            "cpus": vm.get("cpus"),
            "ram_mb": vm.get("ram_mb"),
            "disk_gb": vm.get("disk_gb"),
            "expires_at": vm.get("expires_at"),
        }


def enforce_expiries() -> int:
    """Stop containers & disconnect active sessions for any expired VMs while keeping their files intact."""
    blocked_count = 0
    now_ts = int(time.time())
    with StateLock():
        state = _load_state_unlocked()
        changed = False
        for vm in state.get("vms", {}).values():
            if is_vm_expired(vm, now_ts):
                if not vm.get("expired"):
                    vm["expired"] = True
                    changed = True
                if vm.get("provisioned"):
                    container = vm.get("container_name")
                    rt = _inspect_container_runtime(container)
                    if rt["running"]:
                        subprocess.run(["docker", "stop", "-t", "3", container], capture_output=True)
                        blocked_count += 1
                    uname = vm.get("username")
                    if uname and uname not in RESERVED_USERNAMES:
                        try:
                            pw = pwd.getpwnam(uname)
                            subprocess.run(["pkill", "-TERM", "-u", str(pw.pw_uid)], capture_output=True)
                        except KeyError:
                            pass
        if changed:
            _save_state_unlocked(state)
    return blocked_count


def renew_partition(
    vm_id: str,
    add_days: Optional[int] = None,
    new_expires_at: Optional[int] = None,
    remove_expiry: bool = False,
) -> Dict[str, Any]:
    with StateLock():
        state = _load_state_unlocked()
        vm = state["vms"].get(vm_id)
        if not vm:
            raise ValueError("VM partition not found.")

        now_ts = int(time.time())
        if remove_expiry:
            vm["expires_at"] = None
        elif new_expires_at is not None:
            if int(new_expires_at) <= now_ts:
                raise ValueError("New expiry date must be in the future.")
            vm["expires_at"] = int(new_expires_at)
        elif add_days is not None and int(add_days) > 0:
            base = max(now_ts, int(vm.get("expires_at") or now_ts))
            vm["expires_at"] = base + int(add_days) * 86400
        else:
            raise ValueError("Specify days to add, a new expiry date, or remove expiry.")

        vm["expired"] = False
        vm["admin_stopped"] = False
        _write_vm_env_file(vm)

        if vm.get("provisioned") and vm.get("username"):
            container = vm["container_name"]
            _ensure_vm_disk_mounted(vm["id"], vm["disk_gb"])
            chk = subprocess.run(["docker", "inspect", container], capture_output=True)
            if chk.returncode != 0:
                _start_or_recreate_container(vm)
            else:
                subprocess.run(["docker", "start", container], check=False)
                subprocess.run(
                    ["/usr/local/sbin/partition-port-guard.sh", container, vm["port_specs_iptables"]],
                    check=False,
                )

        _save_state_unlocked(state)
        return enrich_single_vm(vm)


def update_partition(
    vm_id: str,
    name: Optional[str] = None,
    hardware_mode: Optional[str] = None,
    cpus: Optional[float] = None,
    ram_mb: Optional[int] = None,
    port_spec: Optional[str] = None,
    tunnel_mode: Optional[str] = None,
    new_password: Optional[str] = None,
    expires_at: Optional[int] = None,
    remove_expiry: Optional[bool] = None,
) -> Dict[str, Any]:
    with StateLock():
        state = _load_state_unlocked()
        vm = state["vms"].get(vm_id)
        if not vm:
            raise ValueError("VM partition not found.")

        needs_recreate = False
        if name is not None and name.strip():
            vm["name"] = name.strip()

        if tunnel_mode is not None:
            if tunnel_mode not in ("shared", "separate"):
                raise ValueError("Invalid tunnel mode.")
            vm["tunnel_mode"] = tunnel_mode

        if hardware_mode is not None:
            if hardware_mode not in ("full", "limited"):
                raise ValueError("Invalid hardware mode.")
            if hardware_mode != vm.get("hardware_mode", "limited"):
                vm["hardware_mode"] = hardware_mode
                needs_recreate = True
            if hardware_mode == "full":
                if vm.get("cpus") is not None or vm.get("ram_mb") is not None:
                    vm["cpus"] = None
                    vm["ram_mb"] = None
                    needs_recreate = True

        if vm.get("hardware_mode", "limited") == "limited":
            if cpus is not None:
                if cpus < 0.25 or cpus > 4.0:
                    raise ValueError("CPU must be between 0.25 and 4.0.")
                if round(float(cpus), 2) != vm.get("cpus"):
                    vm["cpus"] = round(float(cpus), 2)
                    needs_recreate = True
            if ram_mb is not None:
                if ram_mb < 256 or ram_mb > 6144:
                    raise ValueError("RAM must be between 256 and 6144 MB.")
                if int(ram_mb) != vm.get("ram_mb"):
                    vm["ram_mb"] = int(ram_mb)
                    needs_recreate = True

        if port_spec is not None and port_spec.strip():
            pinfo = parse_and_validate_ports(port_spec, state, exclude_vm_id=vm_id)
            if pinfo["ports"] != vm["ports"]:
                vm["ports"] = pinfo["ports"]
                vm["primary_port"] = pinfo["primary_port"]
                vm["docker_ranges"] = pinfo["docker_ranges"]
                vm["port_specs_iptables"] = pinfo["port_specs_iptables"]
                vm["ports_display"] = pinfo["ports_display"]
                needs_recreate = True

        if remove_expiry:
            vm["expires_at"] = None
            vm["expired"] = False
        elif expires_at is not None:
            vm["expires_at"] = int(expires_at)
            vm["expired"] = is_vm_expired(vm)

        _write_vm_env_file(vm)

        if vm.get("provisioned") and vm.get("username"):
            if new_password and len(new_password) >= 4:
                _configure_host_jump_user(vm["username"], new_password)
                subprocess.run(
                    ["docker", "exec", "-i", vm["container_name"], "chpasswd"],
                    input=f"{vm['username']}:{new_password}\n",
                    text=True,
                    check=False,
                )
            if needs_recreate and not vm.get("admin_stopped") and not is_vm_expired(vm):
                _start_or_recreate_container(vm)

        _save_state_unlocked(state)
        return enrich_single_vm(vm)


def control_partition_power(vm_id: str, action: str) -> Dict[str, Any]:
    if action not in ("start", "stop", "restart"):
        raise ValueError("Invalid power action.")

    with StateLock():
        state = _load_state_unlocked()
        vm = state["vms"].get(vm_id)
        if not vm:
            raise ValueError("VM partition not found.")
        if not vm.get("provisioned") or not vm.get("username"):
            raise ValueError("Partition has not been claimed/provisioned yet.")

        if action in ("start", "restart") and is_vm_expired(vm):
            raise ValueError("Cannot start an expired partition. Use Renew Access first.")

        container = vm["container_name"]
        if action == "stop":
            vm["admin_stopped"] = True
            subprocess.run(["docker", "stop", "-t", "3", container], capture_output=True)
        elif action in ("start", "restart"):
            vm["admin_stopped"] = False
            _ensure_vm_disk_mounted(vm["id"], vm["disk_gb"])
            chk = subprocess.run(["docker", "inspect", container], capture_output=True)
            if chk.returncode != 0:
                _start_or_recreate_container(vm)
            else:
                verb = "restart" if action == "restart" else "start"
                subprocess.run(["docker", verb, container], check=True)
                subprocess.run(
                    ["/usr/local/sbin/partition-port-guard.sh", container, vm["port_specs_iptables"]],
                    check=True,
                )

        _save_state_unlocked(state)
        return enrich_single_vm(vm)


def delete_partition(vm_id: str) -> None:
    with StateLock():
        state = _load_state_unlocked()
        vm = state["vms"].get(vm_id)
        if not vm:
            raise ValueError("VM partition not found.")

        container = vm.get("container_name")
        if container:
            subprocess.run(["docker", "rm", "-f", container], capture_output=True)

        # Safely remove host jump user ONLY if member of vmusers and never super admin
        uname = vm.get("username")
        if uname and uname not in RESERVED_USERNAMES:
            try:
                pw = pwd.getpwnam(uname)
                grp = subprocess.run(["id", "-gn", uname], capture_output=True, text=True)
                if grp.stdout.strip() == "vmusers":
                    subprocess.run(["pkill", "-KILL", "-u", str(pw.pw_uid)], capture_output=True)
                    subprocess.run(["userdel", uname], capture_output=True)
            except KeyError:
                pass

        # Unmount loop disk, detach loop device, & delete folder -> immediately reclaims 100% storage & ports to Super Admin host!
        vm_dir = os.path.join(VMS_ROOT, vm_id)
        home_mnt = os.path.join(vm_dir, "home")
        disk_img = os.path.join(vm_dir, "disk.img")
        if os.path.isdir(home_mnt):
            subprocess.run(["umount", "-l", home_mnt], capture_output=True)
        if os.path.exists(disk_img):
            lo = subprocess.run(["losetup", "-j", disk_img], capture_output=True, text=True)
            for line in lo.stdout.splitlines():
                dev = line.split(":", 1)[0].strip()
                if dev:
                    subprocess.run(["losetup", "-d", dev], capture_output=True)
        if os.path.isdir(vm_dir):
            shutil.rmtree(vm_dir, ignore_errors=True)

        tok = vm.get("invite_token")
        if tok and tok in state["invites"]:
            del state["invites"][tok]

        del state["vms"][vm_id]
        _save_state_unlocked(state)


def _inspect_container_runtime(container_name: str) -> Dict[str, Any]:
    res = subprocess.run(
        [
            "docker", "inspect", "-f",
            "{{.State.Running}}|{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
            container_name,
        ],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return {"running": False, "ip": None}
    parts = res.stdout.strip().split("|")
    running = parts[0] == "true"
    ip = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
    return {"running": running, "ip": ip}


def enrich_single_vm(vm: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(vm)
    vm_dir = os.path.join(VMS_ROOT, vm["id"])
    home_mnt = os.path.join(vm_dir, "home")

    expired_now = is_vm_expired(vm)
    out["is_expired"] = expired_now
    if expired_now:
        out["runtime_status"] = "expired"
        out["container_ip"] = None
    elif not vm.get("provisioned"):
        out["runtime_status"] = "pending_invite"
        out["container_ip"] = None
    else:
        rt = _inspect_container_runtime(vm["container_name"])
        out["container_ip"] = rt["ip"]
        if vm.get("admin_stopped"):
            out["runtime_status"] = "stopped"
        elif rt["running"]:
            out["runtime_status"] = "running"
        else:
            out["runtime_status"] = "stopped"

    disk_used_mb = 0.0
    if os.path.isdir(home_mnt):
        mp = subprocess.run(["mountpoint", "-q", home_mnt])
        if mp.returncode == 0:
            du = shutil.disk_usage(home_mnt)
            disk_used_mb = round(du.used / (1024 * 1024), 1)
        else:
            res = subprocess.run(["du", "-sk", home_mnt], capture_output=True, text=True)
            if res.returncode == 0 and res.stdout.strip():
                kb = int(res.stdout.split()[0])
                disk_used_mb = round(kb / 1024.0, 1)
    out["disk_used_mb"] = disk_used_mb
    out.setdefault("hardware_mode", "limited" if (out.get("cpus") or out.get("ram_mb") or out.get("disk_gb")) else "full")
    return out


def list_partitions() -> List[Dict[str, Any]]:
    with StateLock():
        state = _load_state_unlocked()
    vms = [enrich_single_vm(v) for v in state.get("vms", {}).values()]
    vms.sort(key=lambda x: x.get("created_at", 0), reverse=True)
    return vms


def lookup_shared_tunnel_target(username: str, port: Optional[int] = None) -> Dict[str, Any]:
    uname = (username or "").strip().lower()
    with StateLock():
        state = _load_state_unlocked()
    target_vm = None
    for vm in state.get("vms", {}).values():
        if vm.get("username") == uname:
            target_vm = vm
            break

    if not target_vm:
        return {"ok": False, "status": 404, "reason": f"No VM partition found for user '{uname}'."}
    if is_vm_expired(target_vm):
        return {"ok": False, "status": 403, "reason": "This VM partition has expired. Contact Super Admin to renew access."}
    if target_vm.get("admin_stopped") or not target_vm.get("provisioned"):
        return {"ok": False, "status": 503, "reason": "This VM partition is currently stopped or unprovisioned."}
    if target_vm.get("tunnel_mode") != "shared":
        return {
            "ok": False,
            "status": 403,
            "reason": "Shared Tunnel Mode is disabled for this partition (configured as Fully Separate).",
        }

    chosen_port = int(port) if port is not None else int(target_vm["primary_port"])
    if chosen_port not in target_vm.get("ports", []):
        return {
            "ok": False,
            "status": 403,
            "reason": f"Port {chosen_port} is outside '{uname}' dedicated ports ({target_vm['ports_display']}).",
        }

    rt = _inspect_container_runtime(target_vm["container_name"])
    if not rt["running"] or not rt["ip"]:
        return {"ok": False, "status": 502, "reason": "VM container is not currently running."}

    return {
        "ok": True,
        "ip": rt["ip"],
        "port": chosen_port,
        "vm_id": target_vm["id"],
        "username": uname,
    }


def get_host_telemetry() -> Dict[str, Any]:
    cpus = os.cpu_count() or 1
    load1, load5, load15 = os.getloadavg()

    mem_total_kb = 0
    mem_avail_kb = 0
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    mem_total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    mem_avail_kb = int(line.split()[1])
    except Exception:
        pass

    os.makedirs(VMS_ROOT, exist_ok=True)
    du = shutil.disk_usage(VMS_ROOT)
    vms = list_partitions()

    alloc_ram_mb = sum((v.get("ram_mb") or 0) for v in vms)
    alloc_disk_gb = sum((v.get("disk_gb") or 0) for v in vms)
    alloc_ports = sum(len(v.get("ports", [])) for v in vms)
    running_count = sum(1 for v in vms if v.get("runtime_status") == "running")
    full_hw_count = sum(1 for v in vms if v.get("hardware_mode") == "full")

    return {
        "hostname": os.uname().nodename,
        "lan_ip": SERVER_LAN_IP,
        "domain": SERVER_DOMAIN,
        "brand_name": BRAND_NAME,
        "brand_tagline": BRAND_TAGLINE,
        "super_admin": SUPER_ADMIN_USER,
        "web_terminal_url": f"https://{SERVER_DOMAIN}/ubuntu/",
        "cpu_cores": cpus,
        "load_1m": round(load1, 2),
        "ram_total_mb": round(mem_total_kb / 1024),
        "ram_used_mb": round((mem_total_kb - mem_avail_kb) / 1024),
        "ram_available_mb": round(mem_avail_kb / 1024),
        "ram_allocated_mb": alloc_ram_mb,
        "disk_total_gb": round(du.total / (1024 ** 3), 1),
        "disk_used_gb": round(du.used / (1024 ** 3), 1),
        "disk_free_gb": round(du.free / (1024 ** 3), 1),
        "disk_allocated_gb": alloc_disk_gb,
        "vms_total": len(vms),
        "vms_running": running_count,
        "vms_full_hw": full_hw_count,
        "ports_allocated": alloc_ports,
        "next_suggested_ports": suggest_next_port_range(5),
    }


def resolve_vm_file_path(vm_id: str, rel_path: str = "") -> Tuple[Dict[str, Any], str, str]:
    """Confine file operations strictly inside /srv/partition-vms/<vm_id>/home."""
    with StateLock():
        state = _load_state_unlocked()
    vm = state["vms"].get(vm_id)
    if not vm:
        raise ValueError("VM partition not found.")

    base_dir = os.path.realpath(os.path.join(VMS_ROOT, vm_id, "home"))
    os.makedirs(base_dir, exist_ok=True)
    if vm.get("provisioned"):
        _ensure_vm_disk_mounted(vm_id, vm["disk_gb"])

    cleaned = (rel_path or "").lstrip("/")
    # Default root view: if user home folder exists and rel_path is empty, start at base_dir
    target = os.path.realpath(os.path.join(base_dir, cleaned))
    if target != base_dir and not target.startswith(base_dir + os.sep):
        raise ValueError("Access outside VM filesystem is forbidden.")

    norm_rel = "" if target == base_dir else os.path.relpath(target, base_dir).replace("\\", "/")
    return vm, base_dir, target
