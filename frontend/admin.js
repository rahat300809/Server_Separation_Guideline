let latestOverview = { host: null, vms: [] };
let activeFileVmId = null;
let activeFilePath = '';
let activeExecVmId = null;

// Interactive Free Port Picker state (separate for create & edit modals)
const portState = {
  create: { freePorts: [], selected: new Set(), nextStart: 10000, excludeVmId: null, search: '', totalFree: 0 },
  edit: { freePorts: [], selected: new Set(), nextStart: 10000, excludeVmId: null, search: '', totalFree: 0 },
};

function setInputVal(id, val) {
  const el = document.getElementById(id);
  if (el) {
    el.value = val;
    el.dispatchEvent(new Event('input'));
  }
}

let _portSearchTimers = {};
function searchFreePorts(scope, val) {
  clearTimeout(_portSearchTimers[scope]);
  _portSearchTimers[scope] = setTimeout(() => {
    portState[scope].search = (val || '').trim();
    fetchFreePortsFor(scope, 10000, portState[scope].excludeVmId, 0, false);
  }, 180);
}

function formatExpiry(ts, isExpired) {
  if (!ts) return `<span style="color:var(--text-muted); font-size:11.5px;">No expiry</span>`;
  const d = new Date(ts * 1000);
  const diffMs = d.getTime() - Date.now();
  const dateStr = d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  if (isExpired || diffMs <= 0) {
    return `<span style="color:#b91c1c; font-weight:600; font-size:11.5px;">Expired (${dateStr})</span>`;
  }
  const daysLeft = Math.ceil(diffMs / 86400000);
  return `<span style="color:var(--text-secondary); font-size:11.5px;">Expires ${dateStr} (${daysLeft}d left)</span>`;
}

async function fetchFreePortsFor(scope, startPort = 10000, excludeVmId = null, autoPickCount = 0, append = false) {
  const st = portState[scope];
  st.excludeVmId = excludeVmId;
  const gridEl = document.getElementById(scope === 'create' ? 'cFreePortGrid' : 'eFreePortGrid');
  const metaEl = document.getElementById(scope === 'create' ? 'cFreeTotalMeta' : 'eFreeTotalMeta');
  if (!append) {
    gridEl.innerHTML = '<div style="grid-column:1/-1; color:var(--text-muted); font-size:12px;">Scanning all free ports...</div>';
  }
  try {
    const q = new URLSearchParams({ count: '200', start_port: String(startPort) });
    if (excludeVmId) q.set('exclude_vm_id', excludeVmId);
    if (st.search) q.set('search', st.search);
    const data = await apiFetch(`/vm/api/ports/free?${q.toString()}`);
    const incoming = data.free_ports || [];
    if (append) {
      st.freePorts = Array.from(new Set([...st.freePorts, ...incoming])).sort((a, b) => a - b);
    } else {
      st.freePorts = incoming;
    }
    st.totalFree = data.total_free_count || st.freePorts.length;
    st.nextStart = data.next_start || (st.freePorts.length ? st.freePorts[st.freePorts.length - 1] + 1 : 10000);
    if (metaEl) {
      metaEl.textContent = `${st.totalFree.toLocaleString()} free ports (${data.range_min || 10000}–${data.range_max || 44999}) · Showing ${st.freePorts.length}`;
    }
    if (autoPickCount > 0 && st.selected.size === 0) {
      st.freePorts.slice(0, autoPickCount).forEach((p) => st.selected.add(p));
      syncPortGridToInput(scope);
    }
    renderPortGrid(scope);
  } catch (err) {
    gridEl.innerHTML = `<div style="grid-column:1/-1; color:#b91c1c; font-size:12px;">${escapeHtml(err.message)}</div>`;
  }
}

function renderPortGrid(scope) {
  const st = portState[scope];
  const gridEl = document.getElementById(scope === 'create' ? 'cFreePortGrid' : 'eFreePortGrid');
  const countEl = document.getElementById(scope === 'create' ? 'cPortCount' : 'ePortCount');
  countEl.textContent = String(st.selected.size);

  // Merge currently selected ports into visible grid so they always stay clickable
  const displayPorts = Array.from(new Set([...Array.from(st.selected), ...st.freePorts])).sort((a, b) => a - b);
  if (displayPorts.length === 0) {
    gridEl.innerHTML = '<div style="grid-column:1/-1; color:var(--text-muted); font-size:12px;">No free ports found in this range.</div>';
    return;
  }
  gridEl.innerHTML = displayPorts.map((p) => {
    const sel = st.selected.has(p) ? 'selected' : '';
    return `<button type="button" class="port-chip-btn ${sel}" onclick="togglePortChip('${scope}', ${p})">${p}</button>`;
  }).join('');
}

function togglePortChip(scope, port) {
  const st = portState[scope];
  if (st.selected.has(port)) {
    st.selected.delete(port);
  } else {
    st.selected.add(port);
  }
  syncPortGridToInput(scope);
  renderPortGrid(scope);
}

function autoPickFreePorts(scope, count = 5) {
  const st = portState[scope];
  st.selected.clear();
  st.freePorts.slice(0, count).forEach((p) => st.selected.add(p));
  syncPortGridToInput(scope);
  renderPortGrid(scope);
}

function clearPickedPorts(scope) {
  portState[scope].selected.clear();
  syncPortGridToInput(scope);
  renderPortGrid(scope);
}

function loadMoreFreePorts(scope) {
  const st = portState[scope];
  const next = st.nextStart > 44900 ? 10000 : st.nextStart;
  fetchFreePortsFor(scope, next, st.excludeVmId, 0, true);
}

function syncPortGridToInput(scope) {
  const arr = Array.from(portState[scope].selected).sort((a, b) => a - b);
  document.getElementById(scope === 'create' ? 'cPorts' : 'ePorts').value = arr.join(', ');
  document.getElementById(scope === 'create' ? 'cPortCount' : 'ePortCount').textContent = String(arr.length);
}

function syncInputToPortGrid(scope) {
  const raw = document.getElementById(scope === 'create' ? 'cPorts' : 'ePorts').value;
  const set = new Set();
  for (const tok of raw.split(',')) {
    const t = tok.trim();
    if (/^\d+$/.test(t)) {
      set.add(parseInt(t, 10));
    } else if (/^\d+\s*-\s*\d+$/.test(t)) {
      const [a, b] = t.split('-').map((x) => parseInt(x.trim(), 10));
      if (a <= b && b - a <= 50) {
        for (let p = a; p <= b; p++) set.add(p);
      }
    }
  }
  portState[scope].selected = set;
  renderPortGrid(scope);
}

function toggleExpiryCustom(scope) {
  if (scope === 'create') {
    const v = document.getElementById('cExpiryPreset').value;
    document.getElementById('cExpiryCustom').style.display = v === 'custom' ? 'block' : 'none';
  }
}

function toggleRenewCustom() {
  const v = document.getElementById('rMode').value;
  document.getElementById('rCustomDate').style.display = v === 'custom' ? 'block' : 'none';
}

function showToast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.display = 'block';
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => {
    el.style.display = 'none';
  }, 2600);
}

function openModal(id) {
  document.getElementById(id).classList.add('open');
}

function closeModal(id) {
  document.getElementById(id).classList.remove('open');
}

function escapeHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function formatBytes(bytes) {
  if (!bytes || bytes === 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

function parseOptionalFloat(val) {
  const s = (val ?? '').toString().trim();
  return s === '' ? null : parseFloat(s);
}

function parseOptionalInt(val) {
  const s = (val ?? '').toString().trim();
  return s === '' ? null : parseInt(s, 10);
}

async function apiFetch(url, opts = {}) {
  const res = await fetch(url, opts);
  if (res.status === 401) {
    window.location.href = '/vm/';
    throw new Error('Session expired');
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

async function refreshOverview() {
  try {
    const data = await apiFetch('/vm/api/overview');
    latestOverview = data;
    renderStats(data.host);
    renderTable(data.vms);
  } catch (err) {
    showToast(err.message);
  }
}

function renderStats(h) {
  if (!h) return;
  const cpuPct = Math.min(100, Math.round((h.load_1m / Math.max(1, h.cpu_cores)) * 100));
  document.getElementById('statCpu').textContent = `${h.load_1m} load`;
  document.getElementById('statCpuMeta').textContent = `${h.cpu_cores} physical/vCPU cores available`;
  document.getElementById('barCpu').style.width = `${cpuPct}%`;

  const ramPct = Math.min(100, Math.round((h.ram_used_mb / Math.max(1, h.ram_total_mb)) * 100));
  document.getElementById('statRam').textContent = `${(h.ram_available_mb / 1024).toFixed(1)} GB free`;
  document.getElementById('statRamMeta').textContent =
    `Used ${h.ram_used_mb} / ${h.ram_total_mb} MB` + (h.ram_allocated_mb ? ` · Capped ${h.ram_allocated_mb} MB` : ' · Full HW ready');
  document.getElementById('barRam').style.width = `${ramPct}%`;

  const diskPct = Math.min(100, Math.round((h.disk_used_gb / Math.max(1, h.disk_total_gb)) * 100));
  document.getElementById('statDisk').textContent = `${h.disk_free_gb} GB free`;
  document.getElementById('statDiskMeta').textContent =
    `Used ${h.disk_used_gb} / ${h.disk_total_gb} GB` + (h.disk_allocated_gb ? ` · Quotas ${h.disk_allocated_gb} GB` : ' · Shared SSD');
  document.getElementById('barDisk').style.width = `${diskPct}%`;

  document.getElementById('statVms').textContent = `${h.vms_running} / ${h.vms_total} active`;
  document.getElementById('statPortsMeta').textContent =
    `${h.ports_allocated} dedicated ports reserved · Next: ${h.next_suggested_ports}`;
}

function renderTable(vms) {
  const tbody = document.getElementById('vmTableBody');
  if (!vms || vms.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">
          <h3>No isolated VM partitions yet</h3>
          <p>Click <strong>+ Create Isolated Partition</strong> to divide your server with Full Hardware or custom limits, dedicated ports, and a self-service invite link.</p>
        </td>
      </tr>`;
    return;
  }

  const origin = window.location.origin;
  tbody.innerHTML = vms.map((vm) => {
    let statusBadge = '';
    if (vm.runtime_status === 'expired' || vm.is_expired) {
      statusBadge = `<span class="badge badge-expired"><span class="badge-dot"></span>Expired (Blocked)</span>`;
    } else if (vm.runtime_status === 'running') {
      statusBadge = `<span class="badge badge-running"><span class="badge-dot"></span>Running</span>`;
    } else if (vm.runtime_status === 'pending_invite') {
      statusBadge = `<span class="badge badge-pending"><span class="badge-dot"></span>Invite Pending</span>`;
    } else {
      statusBadge = `<span class="badge badge-stopped"><span class="badge-dot"></span>Stopped</span>`;
    }
    const expiryHtml = `<div style="margin-top:5px;">${formatExpiry(vm.expires_at, vm.is_expired)}</div>`;

    let userCell = '';
    if (vm.username) {
      userCell = `
        <div><span class="code-chip">${escapeHtml(vm.username)}@${escapeHtml((latestOverview.host && latestOverview.host.lan_ip) || "YOUR_SERVER_IP")}</span></div>
        <div style="font-size:11.5px; color:var(--text-muted); margin-top:4px;">Also works at <span class="mono">/ubuntu/</span></div>`;
    } else if (vm.invite_token) {
      const invUrl = `${origin}/vm/invite/${vm.invite_token}`;
      userCell = `
        <button type="button" class="btn btn-secondary btn-sm" onclick="showInviteModal('${escapeHtml(invUrl)}', 'initial_setup')">
          Copy Setup Link
        </button>`;
    } else {
      userCell = `<span style="color:var(--text-muted)">Unclaimed</span>`;
    }

    let hwCell = '';
    const diskLine = `<div style="font-size:12px; color:var(--text-muted); margin-top:4px;">Storage: <strong>${vm.disk_used_mb} MB / ${vm.disk_gb} GB</strong></div>`;
    if (vm.hardware_mode === 'full') {
      hwCell = `<div><span class="badge badge-fullhw">Full Host CPU &amp; RAM</span></div>${diskLine}`;
    } else {
      const c = vm.cpus != null ? `${vm.cpus} vCPU` : 'Full CPU';
      const r = vm.ram_mb != null ? `${vm.ram_mb} MB` : 'Full RAM';
      hwCell = `<div style="font-weight:600;">${c} &middot; ${r}</div>${diskLine}`;
    }

    const individualPorts = Array.isArray(vm.ports) && vm.ports.length <= 12
      ? `<div class="port-pill-list">${vm.ports.map((p) => `<span class="port-pill">${p}</span>`).join('')}</div>`
      : `<span class="code-chip" style="color:var(--accent-primary-hover); border-color:var(--accent-border);">${escapeHtml(vm.ports_display)}</span>`;

    let tunnelCell = '';
    if (vm.tunnel_mode === 'shared') {
      const sharedHref = vm.username ? `${origin}/u/${vm.username}/` : null;
      tunnelCell = `
        <div><span class="badge badge-shared">Shared Tunnel</span></div>
        ${sharedHref ? `<div style="margin-top:5px; font-size:11.5px;"><a href="${escapeHtml(sharedHref)}" target="_blank" class="mono" style="color:var(--accent-primary); font-weight:600; text-decoration:none;">/u/${escapeHtml(vm.username)}/ &nearr;</a></div>` : ''}`;
    } else {
      tunnelCell = `
        <div><span class="badge badge-separate">Fully Separate</span></div>
        <div style="margin-top:4px; font-size:11.5px; color:var(--text-muted);">Self-managed tunnel</div>`;
    }

    const powerButtons = vm.provisioned && !vm.is_expired
      ? (vm.runtime_status === 'running'
          ? `<button class="btn btn-secondary btn-sm" onclick="powerVm('${vm.id}','stop')">Stop</button>
             <button class="btn btn-secondary btn-sm" onclick="powerVm('${vm.id}','restart')">Restart</button>`
          : `<button class="btn btn-primary btn-sm" onclick="powerVm('${vm.id}','start')">Start</button>`)
      : '';

    const renewBtnClass = vm.is_expired ? 'btn btn-primary btn-sm' : 'btn btn-secondary btn-sm';

    return `
      <tr>
        <td>
          <div style="font-weight:700; color:var(--text-primary);">${escapeHtml(vm.name)}</div>
          <div class="mono" style="font-size:11.5px; color:var(--text-muted);">${escapeHtml(vm.container_name)}${vm.container_ip ? ' · ' + escapeHtml(vm.container_ip) : ''}</div>
        </td>
        <td>${userCell}</td>
        <td>${statusBadge}${expiryHtml}</td>
        <td class="tabular">${hwCell}</td>
        <td>${individualPorts}</td>
        <td>${tunnelCell}</td>
        <td>
          <div class="actions-row">
            <button class="${renewBtnClass}" onclick="openRenewModal('${vm.id}', '${escapeHtml(vm.name)}')">${vm.is_expired ? 'Renew Access' : 'Renew / Expiry'}</button>
            <button class="btn btn-secondary btn-sm" onclick="openFilesModal('${vm.id}', '${escapeHtml(vm.username || '')}')">Browse Files</button>
            ${vm.provisioned && vm.runtime_status === 'running' ? `<button class="btn btn-secondary btn-sm" onclick="openExecModal('${vm.id}', '${escapeHtml(vm.name)}')">Root Exec</button>` : ''}
            <button class="btn btn-secondary btn-sm" onclick="generateInviteLink('${vm.id}')">${vm.provisioned ? 'Pass Reset Link' : 'New Invite Link'}</button>
            <button class="btn btn-secondary btn-sm" onclick="openEditModal('${vm.id}')">Edit</button>
            ${powerButtons}
            <button class="btn btn-danger btn-sm" onclick="deleteVm('${vm.id}', '${escapeHtml(vm.name)}', ${vm.disk_gb || 0})">Delete</button>
          </div>
        </td>
      </tr>`;
  }).join('');
}

function selectHardwareMode(scope, mode) {
  if (scope === 'create') {
    document.getElementById('cHardwareMode').value = mode;
    document.getElementById('cardHwFull').classList.toggle('active', mode === 'full');
    document.getElementById('cardHwLimit').classList.toggle('active', mode === 'limited');
    document.getElementById('createLimitDrawer').style.display = mode === 'limited' ? 'block' : 'none';
  } else {
    document.getElementById('eHardwareMode').value = mode;
    document.getElementById('eCardHwFull').classList.toggle('active', mode === 'full');
    document.getElementById('eCardHwLimit').classList.toggle('active', mode === 'limited');
    document.getElementById('editLimitDrawer').style.display = mode === 'limited' ? 'block' : 'none';
  }
}

function selectTunnelCard(inputId, val, sharedId, sepId) {
  document.getElementById(inputId).value = val;
  document.getElementById(sharedId).classList.toggle('active', val === 'shared');
  document.getElementById(sepId).classList.toggle('active', val === 'separate');
}

function toggleCredFields() {
  const mode = document.getElementById('cCredMode').value;
  document.getElementById('manualCredFields').style.display = mode === 'manual' ? 'grid' : 'none';
}

function openCreateModal() {
  document.getElementById('createErr').style.display = 'none';
  document.getElementById('createForm').reset();
  document.getElementById('cDisk').value = '10';
  document.getElementById('cExpiryPreset').value = '30';
  toggleExpiryCustom('create');
  selectHardwareMode('create', 'full');
  selectTunnelCard('cTunnelMode', 'shared', 'cardShared', 'cardSeparate');
  toggleCredFields();
  portState.create.selected.clear();
  portState.create.search = '';
  const srch = document.getElementById('cPortSearch');
  if (srch) srch.value = '';
  openModal('createModal');
  fetchFreePortsFor('create', 10000, null, 5, false);
}

document.getElementById('createForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const errEl = document.getElementById('createErr');
  errEl.style.display = 'none';
  const btn = document.getElementById('createSubmitBtn');
  btn.disabled = true;
  btn.textContent = 'Creating...';

  const hwMode = document.getElementById('cHardwareMode').value;
  const credMode = document.getElementById('cCredMode').value;
  const expPreset = document.getElementById('cExpiryPreset').value;
  let expiryDays = null;
  let expiresAt = null;
  if (expPreset === 'custom') {
    const dtVal = document.getElementById('cExpiryCustom').value;
    if (dtVal) expiresAt = Math.floor(new Date(dtVal).getTime() / 1000);
  } else if (expPreset !== 'never') {
    expiryDays = parseInt(expPreset, 10);
  }

  const payload = {
    name: document.getElementById('cName').value.trim(),
    disk_gb: parseInt(document.getElementById('cDisk').value, 10),
    hardware_mode: hwMode,
    cpus: hwMode === 'limited' ? parseOptionalFloat(document.getElementById('cCpus').value) : null,
    ram_mb: hwMode === 'limited' ? parseOptionalInt(document.getElementById('cRam').value) : null,
    port_spec: document.getElementById('cPorts').value.trim(),
    tunnel_mode: document.getElementById('cTunnelMode').value,
    expiry_days: expiryDays,
    expires_at: expiresAt,
    username: credMode === 'manual' ? document.getElementById('cUsername').value.trim() : null,
    password: credMode === 'manual' ? document.getElementById('cPassword').value : null,
  };

  try {
    const res = await apiFetch('/vm/api/vms', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    closeModal('createModal');
    await refreshOverview();
    if (res.vm && res.vm.invite_token) {
      const url = `${window.location.origin}/vm/invite/${res.vm.invite_token}`;
      showInviteModal(url, 'initial_setup');
    } else {
      showToast('Isolated VM partition created & active!');
    }
  } catch (err) {
    errEl.textContent = err.message;
    errEl.style.display = 'block';
  } finally {
    btn.disabled = false;
    btn.textContent = 'Create Partition';
  }
});

function showInviteModal(url, mode) {
  document.getElementById('inviteUrlText').textContent = url;
  if (mode === 'password_reset') {
    document.getElementById('inviteModalTitle').textContent = 'One-Time Password Reset Link';
    document.getElementById('inviteModalDesc').textContent =
      'Send this link to the user so they can set a new personal password for SSH and ${window.location.host}/ubuntu/.';
  } else {
    document.getElementById('inviteModalTitle').textContent = 'Self-Service Invite & Setup Link';
    document.getElementById('inviteModalDesc').textContent =
      'Send this link to your team member. They will choose their username and password, and immediately gain isolated SSH & Web Terminal access.';
  }
  openModal('inviteModal');
}

function copyInviteUrl(btn) {
  const txt = document.getElementById('inviteUrlText').textContent;
  navigator.clipboard.writeText(txt);
  const old = btn.textContent;
  btn.textContent = 'Copied!';
  setTimeout(() => (btn.textContent = old), 1500);
}

async function generateInviteLink(vmId) {
  try {
    const res = await apiFetch(`/vm/api/vms/${vmId}/invite`, { method: 'POST' });
    await refreshOverview();
    const url = `${window.location.origin}/vm/invite/${res.token}`;
    showInviteModal(url, res.mode);
  } catch (err) {
    showToast(err.message);
  }
}

function openEditModal(vmId) {
  const vm = latestOverview.vms.find((v) => v.id === vmId);
  if (!vm) return;
  document.getElementById('editErr').style.display = 'none';
  document.getElementById('eId').value = vm.id;
  document.getElementById('eName').value = vm.name;
  const hwMode = vm.hardware_mode || 'full';
  selectHardwareMode('edit', hwMode);
  document.getElementById('eCpus').value = vm.cpus != null ? vm.cpus : '';
  document.getElementById('eRam').value = vm.ram_mb != null ? vm.ram_mb : '';
  document.getElementById('eTunnel').value = vm.tunnel_mode;
  document.getElementById('ePass').value = '';
  portState.edit.selected = new Set(vm.ports || []);
  portState.edit.search = '';
  const esrch = document.getElementById('ePortSearch');
  if (esrch) esrch.value = '';
  syncPortGridToInput('edit');
  openModal('editModal');
  fetchFreePortsFor('edit', 10000, vm.id, 0, false);
}

function openRenewModal(vmId, name) {
  document.getElementById('renewErr').style.display = 'none';
  document.getElementById('rId').value = vmId;
  document.getElementById('renewTitle').textContent = `Renew Access — ${name}`;
  document.getElementById('rMode').value = '30';
  toggleRenewCustom();
  openModal('renewModal');
}

document.getElementById('renewForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const vmId = document.getElementById('rId').value;
  const errEl = document.getElementById('renewErr');
  errEl.style.display = 'none';
  const btn = document.getElementById('renewSubmitBtn');
  btn.disabled = true;
  btn.textContent = 'Renewing...';

  const mode = document.getElementById('rMode').value;
  const payload = { add_days: null, expires_at: null, remove_expiry: false };
  if (mode === 'never') {
    payload.remove_expiry = true;
  } else if (mode === 'custom') {
    const dtVal = document.getElementById('rCustomDate').value;
    if (!dtVal) {
      errEl.textContent = 'Please select a future expiry date & time.';
      errEl.style.display = 'block';
      btn.disabled = false;
      btn.textContent = 'Renew & Restore Access';
      return;
    }
    payload.expires_at = Math.floor(new Date(dtVal).getTime() / 1000);
  } else {
    payload.add_days = parseInt(mode, 10);
  }

  try {
    await apiFetch(`/vm/api/vms/${vmId}/renew`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    closeModal('renewModal');
    await refreshOverview();
    showToast('Partition renewed and access restored!');
  } catch (err) {
    errEl.textContent = err.message;
    errEl.style.display = 'block';
  } finally {
    btn.disabled = false;
    btn.textContent = 'Renew & Restore Access';
  }
});

document.getElementById('editForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const vmId = document.getElementById('eId').value;
  const errEl = document.getElementById('editErr');
  errEl.style.display = 'none';
  const btn = document.getElementById('editSubmitBtn');
  btn.disabled = true;
  btn.textContent = 'Applying...';

  const hwMode = document.getElementById('eHardwareMode').value;
  const payload = {
    name: document.getElementById('eName').value.trim(),
    hardware_mode: hwMode,
    cpus: hwMode === 'limited' ? parseOptionalFloat(document.getElementById('eCpus').value) : null,
    ram_mb: hwMode === 'limited' ? parseOptionalInt(document.getElementById('eRam').value) : null,
    port_spec: document.getElementById('ePorts').value.trim(),
    tunnel_mode: document.getElementById('eTunnel').value,
    new_password: document.getElementById('ePass').value || null,
  };

  try {
    await apiFetch(`/vm/api/vms/${vmId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    closeModal('editModal');
    await refreshOverview();
    showToast('Partition configuration updated.');
  } catch (err) {
    errEl.textContent = err.message;
    errEl.style.display = 'block';
  } finally {
    btn.disabled = false;
    btn.textContent = 'Save Changes';
  }
});

async function powerVm(vmId, action) {
  try {
    showToast(`Executing ${action}...`);
    await apiFetch(`/vm/api/vms/${vmId}/power`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    });
    await refreshOverview();
    showToast(`Partition ${action} completed.`);
  } catch (err) {
    showToast(err.message);
  }
}

async function deleteVm(vmId, name, diskGb) {
  if (!confirm(`Permanently delete partition "${name}"?\n\nAll its private files & user account will be erased, and its ${diskGb || ''} GB storage + dedicated ports will immediately return to your Super Admin host pool.`)) {
    return;
  }
  try {
    await apiFetch(`/vm/api/vms/${vmId}`, { method: 'DELETE' });
    await refreshOverview();
    showToast('Partition deleted — storage & ports reclaimed to Super Admin!');
  } catch (err) {
    showToast(err.message);
  }
}

/* ---------------- Super Admin File Explorer ---------------- */

async function openFilesModal(vmId, defaultUser) {
  activeFileVmId = vmId;
  activeFilePath = defaultUser || '';
  openModal('filesModal');
  await loadFilesDir(activeFilePath, true);
}

async function loadFilesDir(relPath, fallbackRoot = false) {
  try {
    const data = await apiFetch(`/vm/api/vms/${activeFileVmId}/files?path=${encodeURIComponent(relPath)}`);
    activeFilePath = data.current_path;
    document.getElementById('filesTitle').textContent =
      `Super Admin File Explorer — ${data.vm_name}${data.username ? ' (' + data.username + ')' : ''}`;
    document.getElementById('filesHostPath').textContent =
      `Host Super-Admin Path: ${data.host_mount}${data.current_path ? '/' + data.current_path : ''}`;
    document.getElementById('fileBreadcrumb').textContent =
      `/home${data.current_path ? '/' + data.current_path : ''}`;

    const listEl = document.getElementById('fileListContainer');
    if (!data.entries || data.entries.length === 0) {
      listEl.innerHTML = `<div style="padding:26px; text-align:center; color:var(--text-muted);">Directory is empty.</div>`;
      return;
    }

    listEl.innerHTML = data.entries.map((item) => {
      const icon = item.is_dir ? '📁' : '📄';
      const meta = item.is_dir ? 'Folder' : formatBytes(item.size);
      const clickAction = item.is_dir
        ? `loadFilesDir('${escapeHtml(item.path)}')`
        : `openFileInEditor('${escapeHtml(item.path)}')`;

      return `
        <div class="file-row">
          <button type="button" class="file-name-btn" onclick="${clickAction}">
            <span>${icon}</span>
            <span>${escapeHtml(item.name)}</span>
          </button>
          <div style="display:flex; align-items:center; gap:10px;">
            <span class="mono" style="font-size:11.5px; color:var(--text-muted);">${escapeHtml(item.mode)} &middot; ${meta}</span>
            ${!item.is_dir ? `<button type="button" class="btn btn-secondary btn-sm" onclick="openFileInEditor('${escapeHtml(item.path)}')">View/Edit</button>` : ''}
            <a class="btn btn-secondary btn-sm" href="/vm/api/vms/${activeFileVmId}/files/download?path=${encodeURIComponent(item.path)}">Download</a>
            <button type="button" class="btn btn-danger btn-sm" onclick="deleteFileItem('${escapeHtml(item.path)}', '${escapeHtml(item.name)}')">Delete</button>
          </div>
        </div>`;
    }).join('');
  } catch (err) {
    if (fallbackRoot && relPath !== '') {
      await loadFilesDir('', false);
    } else {
      showToast(err.message);
    }
  }
}

function fileGoUp() {
  if (!activeFilePath) return;
  const parts = activeFilePath.split('/').filter(Boolean);
  parts.pop();
  loadFilesDir(parts.join('/'));
}

async function promptNewFolder() {
  const name = prompt('Enter new folder name:');
  if (!name || !name.trim()) return;
  const rel = activeFilePath ? `${activeFilePath}/${name.trim()}` : name.trim();
  try {
    await apiFetch(`/vm/api/vms/${activeFileVmId}/files/mkdir`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: rel }),
    });
    await loadFilesDir(activeFilePath);
    showToast('Folder created.');
  } catch (err) {
    showToast(err.message);
  }
}

function openEditorNewFile() {
  const prefix = activeFilePath ? `${activeFilePath}/` : '';
  document.getElementById('editorTitle').textContent = 'Create Text / Code File';
  document.getElementById('editorPath').value = `${prefix}notes.txt`;
  document.getElementById('editorContent').value = '';
  openModal('editorModal');
}

async function openFileInEditor(relPath) {
  try {
    const data = await apiFetch(`/vm/api/vms/${activeFileVmId}/files/read?path=${encodeURIComponent(relPath)}`);
    document.getElementById('editorTitle').textContent = `Editing: ${data.name}`;
    document.getElementById('editorPath').value = data.path;
    document.getElementById('editorContent').value = data.content;
    openModal('editorModal');
  } catch (err) {
    showToast(err.message);
  }
}

async function saveEditedFile() {
  const path = document.getElementById('editorPath').value.trim();
  const content = document.getElementById('editorContent').value;
  if (!path) return;
  try {
    await apiFetch(`/vm/api/vms/${activeFileVmId}/files/write`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, content }),
    });
    closeModal('editorModal');
    await loadFilesDir(activeFilePath);
    showToast('File saved.');
  } catch (err) {
    showToast(err.message);
  }
}

async function uploadSelectedFiles(inputEl) {
  if (!inputEl.files || inputEl.files.length === 0) return;
  const fd = new FormData();
  fd.append('path', activeFilePath);
  for (const f of inputEl.files) {
    fd.append('files', f);
  }
  try {
    showToast('Uploading...');
    await apiFetch(`/vm/api/vms/${activeFileVmId}/files/upload`, {
      method: 'POST',
      body: fd,
    });
    inputEl.value = '';
    await loadFilesDir(activeFilePath);
    showToast('Upload complete.');
  } catch (err) {
    showToast(err.message);
  }
}

function downloadCurrentDirZip() {
  window.location.href = `/vm/api/vms/${activeFileVmId}/files/download?path=${encodeURIComponent(activeFilePath)}`;
}

async function deleteFileItem(relPath, name) {
  if (!confirm(`Delete "${name}" from this partition?`)) return;
  try {
    await apiFetch(`/vm/api/vms/${activeFileVmId}/files?path=${encodeURIComponent(relPath)}`, {
      method: 'DELETE',
    });
    await loadFilesDir(activeFilePath);
    showToast('Deleted.');
  } catch (err) {
    showToast(err.message);
  }
}

/* ---------------- Super Admin Root Exec ---------------- */

function openExecModal(vmId, vmName) {
  activeExecVmId = vmId;
  document.getElementById('execTitle').textContent = `Root Exec — ${vmName}`;
  document.getElementById('execInput').value = '';
  document.getElementById('execOutput').textContent = 'Ready.';
  openModal('execModal');
}

document.getElementById('execForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const cmd = document.getElementById('execInput').value.trim();
  if (!cmd || !activeExecVmId) return;
  const btn = document.getElementById('execBtn');
  const out = document.getElementById('execOutput');
  btn.disabled = true;
  out.textContent = 'Running...';
  try {
    const res = await apiFetch(`/vm/api/vms/${activeExecVmId}/exec`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ command: cmd }),
    });
    out.textContent = `[exit ${res.exit_code}]\n${res.stdout || ''}${res.stderr ? '\n[stderr]\n' + res.stderr : ''}`;
  } catch (err) {
    out.textContent = `Error: ${err.message}`;
  } finally {
    btn.disabled = false;
  }
});

async function logout() {
  await fetch('/vm/api/logout', { method: 'POST' });
  window.location.href = '/vm/';
}

refreshOverview();
setInterval(refreshOverview, 15000);
