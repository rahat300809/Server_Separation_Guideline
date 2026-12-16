import asyncio
import base64
import hashlib
import hmac
import io
import json
import os
import shutil
import stat
import subprocess
import time
import zipfile
from typing import List, Optional

import httpx
import websockets
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel

import vm_manager

FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
COOKIE_NAME = "partition_vm_admin"
SESSION_TTL = 86400 * 7  # 7 days

app = FastAPI(title="Server Partition Control Plane", docs_url=None, redoc_url=None)


async def _expiry_watchdog_loop():
    while True:
        try:
            await asyncio.to_thread(vm_manager.enforce_expiries)
        except Exception:
            pass
        await asyncio.sleep(30)


@app.on_event("startup")
async def _on_startup():
    asyncio.create_task(_expiry_watchdog_loop())


# ---------------------------------------------------------------------------
# Signed Cookie Session Helpers
# ---------------------------------------------------------------------------

def _sign_session(username: str) -> str:
    secret = vm_manager.get_secret_key().encode("utf-8")
    payload = json.dumps({"u": username, "exp": int(time.time()) + SESSION_TTL}).encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).decode("ascii")
    sig = hmac.new(secret, b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_session_cookie(token: Optional[str]) -> Optional[str]:
    if not token or "." not in token:
        return None
    b64, sig = token.rsplit(".", 1)
    secret = vm_manager.get_secret_key().encode("utf-8")
    expected = hmac.new(secret, b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(b64.encode("ascii")).decode("utf-8"))
        if data.get("exp", 0) < int(time.time()):
            return None
        if data.get("u") == vm_manager.SUPER_ADMIN_USER:
            return data["u"]
    except Exception:
        return None
    return None


def require_admin(request: Request) -> str:
    user = _verify_session_cookie(request.cookies.get(COOKIE_NAME))
    if not user:
        raise HTTPException(status_code=401, detail="Super Admin authentication required.")
    return user


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    username: str
    password: str


class CreateVMRequest(BaseModel):
    name: str
    disk_gb: int = 10
    hardware_mode: str = "full"  # "full" (Full CPU & RAM) | "limited"
    cpus: Optional[float] = None
    ram_mb: Optional[int] = None
    port_spec: str
    tunnel_mode: str = "shared"  # "shared" | "separate"
    expires_at: Optional[int] = None
    expiry_days: Optional[int] = None
    username: Optional[str] = None
    password: Optional[str] = None


class UpdateVMRequest(BaseModel):
    name: Optional[str] = None
    hardware_mode: Optional[str] = None
    cpus: Optional[float] = None
    ram_mb: Optional[int] = None
    port_spec: Optional[str] = None
    tunnel_mode: Optional[str] = None
    new_password: Optional[str] = None
    expires_at: Optional[int] = None
    remove_expiry: Optional[bool] = None


class RenewVMRequest(BaseModel):
    add_days: Optional[int] = None
    expires_at: Optional[int] = None
    remove_expiry: bool = False


class PowerRequest(BaseModel):
    action: str  # "start" | "stop" | "restart"


class ClaimInviteRequest(BaseModel):
    username: str
    password: str


class FileWriteRequest(BaseModel):
    path: str
    content: str


class MkdirRequest(BaseModel):
    path: str


class AdminExecRequest(BaseModel):
    command: str


# ---------------------------------------------------------------------------
# Portal UI Pages & Static Assets
# ---------------------------------------------------------------------------

NO_CACHE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
    "CDN-Cache-Control": "no-store",
    "Cloudflare-CDN-Cache-Control": "no-store",
}


@app.get("/vm", response_class=HTMLResponse)
@app.get("/vm/", response_class=HTMLResponse)
async def serve_portal_home(request: Request):
    user = _verify_session_cookie(request.cookies.get(COOKIE_NAME))
    page = "admin.html" if user else "login.html"
    return FileResponse(
        os.path.join(FRONTEND_DIR, page),
        headers=NO_CACHE_HEADERS,
    )


@app.get("/vm/invite/{token}", response_class=HTMLResponse)
async def serve_invite_page(token: str):
    return FileResponse(
        os.path.join(FRONTEND_DIR, "invite.html"),
        headers=NO_CACHE_HEADERS,
    )


@app.get("/vm/static/{filename}")
async def serve_static_asset(filename: str):
    safe_name = os.path.basename(filename)
    full = os.path.join(FRONTEND_DIR, safe_name)
    if not os.path.isfile(full):
        raise HTTPException(status_code=404, detail="Asset not found.")
    return FileResponse(full, headers=NO_CACHE_HEADERS)


# ---------------------------------------------------------------------------
# Auth Endpoints
# ---------------------------------------------------------------------------

@app.post("/vm/api/login")
async def api_login(body: LoginRequest, response: Response):
    if not vm_manager.verify_super_admin(body.username, body.password):
        raise HTTPException(status_code=401, detail="Invalid Super Admin username or password.")
    tok = _sign_session(vm_manager.SUPER_ADMIN_USER)
    response.set_cookie(
        key=COOKIE_NAME,
        value=tok,
        max_age=SESSION_TTL,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return {"ok": True, "username": vm_manager.SUPER_ADMIN_USER}


@app.post("/vm/api/logout")
async def api_logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return {"ok": True}


@app.get("/vm/api/branding")
async def api_branding():
    return {
        "brand_name": vm_manager.BRAND_NAME,
        "brand_tagline": vm_manager.BRAND_TAGLINE,
        "domain": vm_manager.SERVER_DOMAIN,
        "lan_ip": vm_manager.SERVER_LAN_IP,
        "super_admin": vm_manager.SUPER_ADMIN_USER,
    }


@app.get("/vm/api/me")
async def api_me(request: Request):
    user = _verify_session_cookie(request.cookies.get(COOKIE_NAME))
    return {"authenticated": bool(user), "username": user}


# ---------------------------------------------------------------------------
# Self-Service Invite Onboarding Endpoints (Public with valid token)
# ---------------------------------------------------------------------------

@app.get("/vm/api/invite/{token}")
async def api_get_invite(token: str):
    try:
        return vm_manager.get_invite_details(token)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/vm/api/invite/{token}/claim")
async def api_claim_invite(token: str, body: ClaimInviteRequest):
    try:
        result = await asyncio.to_thread(vm_manager.claim_invite, token, body.username, body.password)
        return {"ok": True, "vm": result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------------------------------------------------------------------------
# Super Admin VM Orchestration Endpoints
# ---------------------------------------------------------------------------

@app.get("/vm/api/overview")
async def api_overview(_admin: str = Depends(require_admin)):
    await asyncio.to_thread(vm_manager.enforce_expiries)
    host = await asyncio.to_thread(vm_manager.get_host_telemetry)
    vms = await asyncio.to_thread(vm_manager.list_partitions)
    return {"host": host, "vms": vms}


@app.get("/vm/api/ports/free")
async def api_free_ports(
    count: int = 200,
    start_port: int = 10000,
    exclude_vm_id: Optional[str] = None,
    search: Optional[str] = None,
    _admin: str = Depends(require_admin),
):
    safe_count = max(20, min(500, count))
    return await asyncio.to_thread(vm_manager.get_free_ports, safe_count, start_port, exclude_vm_id, search)


@app.post("/vm/api/vms")
async def api_create_vm(body: CreateVMRequest, _admin: str = Depends(require_admin)):
    try:
        vm = await asyncio.to_thread(
            vm_manager.create_partition,
            body.name,
            body.disk_gb,
            body.port_spec,
            body.tunnel_mode,
            body.hardware_mode,
            body.cpus,
            body.ram_mb,
            body.expires_at,
            body.expiry_days,
            body.username,
            body.password,
        )
        return {"ok": True, "vm": vm}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.patch("/vm/api/vms/{vm_id}")
async def api_update_vm(vm_id: str, body: UpdateVMRequest, _admin: str = Depends(require_admin)):
    try:
        vm = await asyncio.to_thread(
            vm_manager.update_partition,
            vm_id,
            body.name,
            body.hardware_mode,
            body.cpus,
            body.ram_mb,
            body.port_spec,
            body.tunnel_mode,
            body.new_password,
            body.expires_at,
            body.remove_expiry,
        )
        return {"ok": True, "vm": vm}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/vm/api/vms/{vm_id}/renew")
async def api_renew_vm(vm_id: str, body: RenewVMRequest, _admin: str = Depends(require_admin)):
    try:
        vm = await asyncio.to_thread(
            vm_manager.renew_partition,
            vm_id,
            body.add_days,
            body.expires_at,
            body.remove_expiry,
        )
        return {"ok": True, "vm": vm}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/vm/api/vms/{vm_id}/power")
async def api_power_vm(vm_id: str, body: PowerRequest, _admin: str = Depends(require_admin)):
    try:
        vm = await asyncio.to_thread(vm_manager.control_partition_power, vm_id, body.action)
        return {"ok": True, "vm": vm}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/vm/api/vms/{vm_id}/invite")
async def api_generate_invite(vm_id: str, _admin: str = Depends(require_admin)):
    try:
        res = await asyncio.to_thread(vm_manager.generate_invite_link_token, vm_id)
        return {"ok": True, **res}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.delete("/vm/api/vms/{vm_id}")
async def api_delete_vm(vm_id: str, _admin: str = Depends(require_admin)):
    try:
        await asyncio.to_thread(vm_manager.delete_partition, vm_id)
        return {"ok": True}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/vm/api/vms/{vm_id}/exec")
async def api_admin_exec(vm_id: str, body: AdminExecRequest, _admin: str = Depends(require_admin)):
    vms = await asyncio.to_thread(vm_manager.list_partitions)
    target = next((v for v in vms if v["id"] == vm_id), None)
    if not target or not target.get("provisioned"):
        raise HTTPException(status_code=400, detail="VM is not provisioned yet.")
    if target.get("runtime_status") != "running":
        raise HTTPException(status_code=400, detail="VM must be running to execute commands.")

    def _run():
        res = subprocess.run(
            ["docker", "exec", "-u", "root", target["container_name"], "/bin/bash", "-lc", body.command],
            capture_output=True,
            text=True,
            timeout=25,
        )
        return {"exit_code": res.returncode, "stdout": res.stdout, "stderr": res.stderr}

    try:
        out = await asyncio.to_thread(_run)
        return {"ok": True, **out}
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=408, detail="Command timed out after 25s.")


# ---------------------------------------------------------------------------
# Super Admin Tenant File Manager Endpoints
# ---------------------------------------------------------------------------

def _chown_tenant_and_acl(path: str):
    """Keep UID 1000 ownership for tenant usability while preserving Super Admin ACL."""
    try:
        os.chown(path, 1000, 1000)
    except Exception:
        pass
    subprocess.run(
        ["setfacl", "-m", f"u:{vm_manager.SUPER_ADMIN_USER}:rwx", path],
        check=False,
    )


@app.get("/vm/api/vms/{vm_id}/files")
async def api_list_files(vm_id: str, path: str = "", _admin: str = Depends(require_admin)):
    try:
        vm, base_dir, target = await asyncio.to_thread(vm_manager.resolve_vm_file_path, vm_id, path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # If root requested and user directory exists, auto-jump on initial blank only if requested
    if not os.path.exists(target):
        raise HTTPException(status_code=404, detail="Directory does not exist.")
    if not os.path.isdir(target):
        raise HTTPException(status_code=400, detail="Path is not a directory.")

    entries = []
    for entry in os.scandir(target):
        if entry.name == "lost+found" and target == base_dir:
            continue
        try:
            st = entry.stat(follow_symlinks=False)
            is_dir = stat.S_ISDIR(st.st_mode)
            rel_entry = os.path.relpath(entry.path, base_dir).replace("\\", "/")
            entries.append({
                "name": entry.name,
                "path": rel_entry,
                "is_dir": is_dir,
                "size": 0 if is_dir else st.st_size,
                "mtime": int(st.st_mtime),
                "mode": stat.filemode(st.st_mode),
            })
        except Exception:
            continue

    entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
    current_rel = "" if target == base_dir else os.path.relpath(target, base_dir).replace("\\", "/")
    return {
        "vm_id": vm_id,
        "vm_name": vm["name"],
        "username": vm.get("username"),
        "host_mount": base_dir,
        "current_path": current_rel,
        "entries": entries,
    }


@app.get("/vm/api/vms/{vm_id}/files/read")
async def api_read_file(vm_id: str, path: str, _admin: str = Depends(require_admin)):
    try:
        _vm, base_dir, target = await asyncio.to_thread(vm_manager.resolve_vm_file_path, vm_id, path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="File not found.")
    size = os.path.getsize(target)
    if size > 1024 * 1024:
        raise HTTPException(status_code=400, detail="File exceeds 1 MB preview limit. Use Download instead.")

    with open(target, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="Binary file cannot be edited as UTF-8 text. Use Download.")

    rel = os.path.relpath(target, base_dir).replace("\\", "/")
    return {"path": rel, "name": os.path.basename(target), "size": size, "content": text}


@app.post("/vm/api/vms/{vm_id}/files/write")
async def api_write_file(vm_id: str, body: FileWriteRequest, _admin: str = Depends(require_admin)):
    try:
        _vm, _base_dir, target = await asyncio.to_thread(vm_manager.resolve_vm_file_path, vm_id, body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(body.content)
    _chown_tenant_and_acl(target)
    return {"ok": True}


@app.post("/vm/api/vms/{vm_id}/files/mkdir")
async def api_mkdir(vm_id: str, body: MkdirRequest, _admin: str = Depends(require_admin)):
    try:
        _vm, _base_dir, target = await asyncio.to_thread(vm_manager.resolve_vm_file_path, vm_id, body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    os.makedirs(target, exist_ok=True)
    _chown_tenant_and_acl(target)
    return {"ok": True}


@app.post("/vm/api/vms/{vm_id}/files/upload")
async def api_upload_files(
    vm_id: str,
    path: str = Form(""),
    files: List[UploadFile] = File(...),
    _admin: str = Depends(require_admin),
):
    try:
        _vm, _base_dir, target_dir = await asyncio.to_thread(vm_manager.resolve_vm_file_path, vm_id, path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not os.path.isdir(target_dir):
        raise HTTPException(status_code=400, detail="Destination folder does not exist.")

    saved = []
    for uf in files:
        fname = os.path.basename(uf.filename or "uploaded_file")
        dest = os.path.join(target_dir, fname)
        with open(dest, "wb") as out:
            while True:
                chunk = await uf.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
        _chown_tenant_and_acl(dest)
        saved.append(fname)

    return {"ok": True, "uploaded": saved}


@app.get("/vm/api/vms/{vm_id}/files/download")
async def api_download_file(vm_id: str, path: str, _admin: str = Depends(require_admin)):
    try:
        _vm, _base_dir, target = await asyncio.to_thread(vm_manager.resolve_vm_file_path, vm_id, path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not os.path.exists(target):
        raise HTTPException(status_code=404, detail="Path not found.")

    if os.path.isfile(target):
        return FileResponse(target, filename=os.path.basename(target))

    # Directory -> stream as zip archive
    buf = io.BytesIO()
    folder_name = os.path.basename(target.rstrip("/")) or f"vm_{vm_id}_home"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _dirs, fnames in os.walk(target):
            for fn in fnames:
                fp = os.path.join(root, fn)
                arcname = os.path.relpath(fp, target)
                try:
                    zf.write(fp, arcname)
                except Exception:
                    continue
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{folder_name}.zip"'},
    )


@app.delete("/vm/api/vms/{vm_id}/files")
async def api_delete_file(vm_id: str, path: str, _admin: str = Depends(require_admin)):
    if not path or not path.strip("/"):
        raise HTTPException(status_code=400, detail="Cannot delete root mount directory.")
    try:
        _vm, base_dir, target = await asyncio.to_thread(vm_manager.resolve_vm_file_path, vm_id, path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if target == base_dir or not os.path.exists(target):
        raise HTTPException(status_code=404, detail="Target not found.")

    if os.path.isdir(target) and not os.path.islink(target):
        shutil.rmtree(target)
    else:
        os.remove(target)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Shared Tunnel Reverse Proxy (HTTP + WebSocket for /u/{username} & /app/{username}/{port})
# ---------------------------------------------------------------------------

HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}


async def _proxy_http_to_vm(request: Request, username: str, port: Optional[int], subpath: str) -> Response:
    lookup = await asyncio.to_thread(vm_manager.lookup_shared_tunnel_target, username, port)
    if not lookup.get("ok"):
        return HTMLResponse(
            status_code=lookup.get("status", 502),
            content=f"""<!doctype html><html><head><meta charset="utf-8"><title>Shared Tunnel Gateway</title>
            <style>body{{background:#f4f7fb;color:#0f172a;font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}}
            .box{{background:#ffffff;border:1px solid rgba(15,23,42,0.1);box-shadow:0 18px 40px -12px rgba(15,23,42,0.12);padding:28px 32px;border-radius:16px;max-width:520px}}
            h2{{margin:0 0 10px;font-size:18px;color:#0d9488}}p{{margin:0;color:#475569;line-height:1.5;font-size:14px}}</style></head>
            <body><div class="box"><h2>Shared Tunnel Gateway</h2><p>{lookup.get('reason')}</p></div></body></html>""",
        )

    qs = request.url.query
    clean_sub = subpath.lstrip("/")
    target_url = f"http://{lookup['ip']}:{lookup['port']}/{clean_sub}"
    if qs:
        target_url += f"?{qs}"

    fwd_headers = {
        k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP_HEADERS
    }
    fwd_headers["X-Forwarded-Host"] = request.headers.get("host", vm_manager.SERVER_DOMAIN)
    fwd_headers["X-Forwarded-Proto"] = request.headers.get("x-forwarded-proto", "https")

    body = await request.body()
    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=30.0) as client:
            resp = await client.request(
                method=request.method,
                url=target_url,
                headers=fwd_headers,
                content=body,
            )
    except httpx.ConnectError:
        return HTMLResponse(
            status_code=502,
            content=f"""<!doctype html><html><head><meta charset="utf-8"><title>No Service Listening</title>
            <style>body{{background:#f4f7fb;color:#0f172a;font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}}
            .box{{background:#ffffff;border:1px solid rgba(15,23,42,0.1);box-shadow:0 18px 40px -12px rgba(15,23,42,0.12);padding:28px 32px;border-radius:16px;max-width:520px}}
            code{{background:#f1f5f9;padding:2px 6px;border-radius:5px;color:#0f766e}}
            h2{{margin:0 0 10px;font-size:18px;color:#d97706}}p{{margin:0;color:#475569;line-height:1.5;font-size:14px}}</style></head>
            <body><div class="box"><h2>No Service Listening on Port {lookup['port']}</h2>
            <p>Partition <code>{lookup['username']}</code> is active in Shared Tunnel Mode, but no app is currently listening on <code>0.0.0.0:{lookup['port']}</code> inside the VM.</p></div></body></html>""",
        )

    out_headers = {
        k: v for k, v in resp.headers.items() if k.lower() not in HOP_BY_HOP_HEADERS
    }
    return Response(content=resp.content, status_code=resp.status_code, headers=out_headers)


async def _proxy_ws_to_vm(ws: WebSocket, username: str, port: Optional[int], subpath: str):
    lookup = await asyncio.to_thread(vm_manager.lookup_shared_tunnel_target, username, port)
    if not lookup.get("ok"):
        await ws.close(code=1008)
        return

    await ws.accept()
    qs = ws.url.query
    clean_sub = subpath.lstrip("/")
    target_ws_url = f"ws://{lookup['ip']}:{lookup['port']}/{clean_sub}"
    if qs:
        target_ws_url += f"?{qs}"

    try:
        async with websockets.connect(target_ws_url) as upstream:
            async def client_to_upstream():
                try:
                    while True:
                        msg = await ws.receive()
                        if msg.get("type") == "websocket.disconnect":
                            break
                        if "text" in msg and msg["text"] is not None:
                            await upstream.send(msg["text"])
                        elif "bytes" in msg and msg["bytes"] is not None:
                            await upstream.send(msg["bytes"])
                except WebSocketDisconnect:
                    pass

            async def upstream_to_client():
                try:
                    async for data in upstream:
                        if isinstance(data, bytes):
                            await ws.send_bytes(data)
                        else:
                            await ws.send_text(data)
                except Exception:
                    pass

            done, pending = await asyncio.wait(
                [asyncio.create_task(client_to_upstream()), asyncio.create_task(upstream_to_client())],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for t in pending:
                t.cancel()
    except Exception:
        try:
            await ws.close(code=1011)
        except Exception:
            pass


ALL_HTTP_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


@app.api_route("/u/{username}", methods=ALL_HTTP_METHODS)
async def shared_user_root(request: Request, username: str):
    if not request.url.path.endswith("/"):
        qs = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(url=f"/u/{username}/{qs}", status_code=307)
    return await _proxy_http_to_vm(request, username, None, "")


@app.api_route("/u/{username}/{subpath:path}", methods=ALL_HTTP_METHODS)
async def shared_user_subpath(request: Request, username: str, subpath: str):
    return await _proxy_http_to_vm(request, username, None, subpath)


@app.websocket("/u/{username}")
@app.websocket("/u/{username}/")
async def shared_user_ws_root(ws: WebSocket, username: str):
    await _proxy_ws_to_vm(ws, username, None, "")


@app.websocket("/u/{username}/{subpath:path}")
async def shared_user_ws_subpath(ws: WebSocket, username: str, subpath: str):
    await _proxy_ws_to_vm(ws, username, None, subpath)


@app.api_route("/vm-app/{username}/{port}", methods=ALL_HTTP_METHODS)
async def shared_app_root(request: Request, username: str, port: int):
    if not request.url.path.endswith("/"):
        qs = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(url=f"/vm-app/{username}/{port}/{qs}", status_code=307)
    return await _proxy_http_to_vm(request, username, port, "")


@app.api_route("/vm-app/{username}/{port}/{subpath:path}", methods=ALL_HTTP_METHODS)
async def shared_app_subpath(request: Request, username: str, port: int, subpath: str):
    return await _proxy_http_to_vm(request, username, port, subpath)


@app.websocket("/vm-app/{username}/{port}")
@app.websocket("/vm-app/{username}/{port}/")
async def shared_app_ws_root(ws: WebSocket, username: str, port: int):
    await _proxy_ws_to_vm(ws, username, port, "")


@app.websocket("/vm-app/{username}/{port}/{subpath:path}")
async def shared_app_ws_subpath(ws: WebSocket, username: str, port: int, subpath: str):
    await _proxy_ws_to_vm(ws, username, port, subpath)
