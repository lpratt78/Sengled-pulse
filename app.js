import { cmd, Deframer, parse, hex, BROADCAST, SPP_UUID } from './pulse.js';

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const GAP = 80, TIMEOUT = 3000;

// ---------- log ----------
const logLines = [];
function log(msg) {
  const t = new Date().toLocaleTimeString([], { hour12: false });
  logLines.push(`${t} ${msg}`);
  if (logLines.length > 400) logLines.shift();
  $('log').textContent = logLines.join('\n');
  $('log').scrollTop = 1e9;
}
$('copyLog').onclick = () => navigator.clipboard.writeText(logLines.join('\n')).then(() => log('(log copied)'));
$('clearLog').onclick = () => { logLines.length = 0; $('log').textContent = ''; };

function setStatus(text, kind = '') { $('status').textContent = text; $('dot').className = 'dot ' + kind; }
function showError(msg) { const e = $('error'); e.textContent = msg || ''; e.classList.toggle('hidden', !msg); }

// ---------- connection ----------
class Pulse {
  port = null; reader = null; writer = null; waiters = []; chain = Promise.resolve(); open = false;

  async connect(port) {
    this.port = port;
    await port.open({ baudRate: 115200 });
    this.writer = port.writable.getWriter();
    this.open = true;
    this.readLoop();
    log('connected');
  }

  async readLoop() {
    const df = new Deframer();
    try {
      this.reader = this.port.readable.getReader();
      while (true) {
        const { value, done } = await this.reader.read();
        if (done) break;
        for (const pkt of df.feed(value)) {
          log('RX ' + hex(pkt));
          const msg = parse(pkt);
          if (msg) this.dispatch(msg);
        }
      }
    } catch (e) { log('read ended: ' + e.message); }
    this.open = false;
    onDisconnected();
  }

  dispatch(msg) {
    const i = this.waiters.findIndex((w) => w.type === msg.type && (w.node == null || w.node === 0 || w.node === msg.node));
    if (i >= 0) { const [w] = this.waiters.splice(i, 1); clearTimeout(w.timer); w.resolve(msg); }
  }

  // serialize all writes; optional expected reply
  send(frame, expect) {
    const job = this.chain.then(async () => {
      if (!this.open) throw new Error('Not connected');
      let p = null;
      if (expect) p = new Promise((resolve, reject) => {
        const w = { ...expect, resolve, timer: setTimeout(() => { this.waiters = this.waiters.filter((x) => x !== w); reject(new Error('No reply')); }, TIMEOUT) };
        this.waiters.push(w);
      });
      log('TX ' + hex(frame));
      await this.writer.write(frame);
      await sleep(GAP);
      return p;
    });
    this.chain = job.catch(() => {});
    return job;
  }

  async close() {
    this.open = false;
    try { await this.reader?.cancel(); } catch {}
    try { this.reader?.releaseLock(); } catch {}
    try { this.writer?.releaseLock(); } catch {}
    try { await this.port?.close(); } catch {}
  }

  nodes() { return this.send(cmd.queryNodes(), { type: 'nodes' }); }
  lamp(node) { return this.send(cmd.queryLamp(node), { type: 'lamp', node }); }
  speaker() { return this.send(cmd.querySpeaker(0), { type: 'speaker', node: 0 }); }
}

let pulse = null;
let nodes = [0];

// latest-value-wins throttle for sliders (the bulbs choke on floods)
function throttled(fn, ms = 180) {
  let busy = false, pending = null;
  const run = async (v) => {
    busy = true;
    try { await fn(v); } catch (e) { showError(e.message); }
    await sleep(ms);
    busy = false;
    if (pending !== null) { const p = pending; pending = null; run(p); }
  };
  return (v) => { if (busy) pending = v; else run(v); };
}

// ---------- UI ----------
function lightCard(key, label, sub, dest) {
  const el = document.createElement('div');
  el.className = 'card';
  el.innerHTML = `
    <div class="row">
      <div class="left"><div class="glow" data-glow></div><div><div class="title">${label}</div><div class="sub">${sub}</div></div></div>
      <label class="toggle"><input type="checkbox" data-power><span></span></label>
    </div>
    <div class="slider"><input type="range" min="1" max="100" value="100" data-bri><div class="val" data-val>100%</div></div>`;
  const power = el.querySelector('[data-power]'), bri = el.querySelector('[data-bri]');
  const val = el.querySelector('[data-val]'), glow = el.querySelector('[data-glow]');
  const paint = () => { glow.classList.toggle('on', power.checked); glow.style.setProperty('--level', 0.35 + 0.65 * bri.value / 100); val.textContent = bri.value + '%'; };
  power.onchange = async () => {
    paint();
    try { await pulse.send(cmd.power(power.checked, dest)); if (dest === BROADCAST) syncAll({ on: power.checked }); }
    catch (e) { showError(e.message); }
  };
  const sendBri = throttled(async (v) => {
    const anyOff = dest === BROADCAST && [...cards].some(([k, c]) => k !== 'all' && !c.isOn());
    if (!power.checked || anyOff) { power.checked = true; await pulse.send(cmd.power(true, dest)); }
    await pulse.send(cmd.brightness(v, dest));
    if (dest === BROADCAST) syncAll({ on: true, b: v });
    paint();
  });
  bri.oninput = () => { paint(); sendBri(+bri.value); };
  el.isOn = () => power.checked;
  el.set = ({ on, b }) => { if (on != null) power.checked = on; if (b != null && b >= 1 && b <= 100) bri.value = b; paint(); };
  el.dataset.key = key;
  paint();
  return el;
}

const cards = new Map();
function syncAll(state) { for (const [k, c] of cards) if (k !== 'all') c.set(state); }

function buildLights(bulbs, hasLink) {
  const box = $('lights'); box.innerHTML = ''; cards.clear();
  if (bulbs.length > 1) { const c = lightCard('all', 'All lights', `${bulbs.length} bulbs`, BROADCAST); cards.set('all', c); box.append(c); }
  bulbs.forEach((n, i) => {
    const master = n === 0 && !hasLink;
    const label = master ? (bulbs.length > 1 ? 'Master bulb' : 'Light') : `${i + 1}`;
    const sub = master ? 'Paired to this phone' : (hasLink ? 'Via Pulse Link' : 'Satellite') + ' · ' + n.toString(16).padStart(8, '0');
    const c = lightCard(n, label, sub, n);
    cards.set(n, c); box.append(c);
  });
  box.classList.remove('hidden');
}

const sendVol = throttled((v) => pulse.send(cmd.volume(v)));
$('vol').oninput = () => { $('volVal').textContent = $('vol').value; sendVol(+$('vol').value); };
$('mute').onchange = () => pulse.send(cmd.mute($('mute').checked)).catch((e) => showError(e.message));

// Pulse Link detection. The Link is node 0 with satellites behind it; it has no light of its own.
// Auto: node 0 counts as the Link if it doesn't give a normal lamp state (no reply, or 255 "empty" values).
// The user can force it either way with the "Pulse Link hub" switch (remembered on this device).
const isLink = (s) => !s || s.b1 > 100 || s.b2 > 100;
const pct = (s) => (s.b2 <= 100 ? s.b2 : s.b1 <= 100 ? s.b1 : null);
const store = { get(k) { try { return localStorage.getItem(k); } catch { return null; } },
                set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch {} } };
let lastStates = new Map();

function linkMode(auto) {
  const saved = store.get('pulse.link');
  return saved === 'on' ? true : saved === 'off' ? false : auto;
}

async function refresh() {
  showError('');
  try {
    const r = await pulse.nodes(); nodes = r.nodes.length ? r.nodes : [0];
  } catch { nodes = [0]; log('node list: no reply, assuming one bulb'); }
  const states = new Map();
  for (const n of nodes) {
    try { states.set(n, await pulse.lamp(n)); } catch (e) { log(`lamp ${n.toString(16)}: ${e.message}`); }
  }
  lastStates = states;
  render();
  try {
    const s = await pulse.speaker();
    $('vol').value = s.volume; $('volVal').textContent = s.volume; $('mute').checked = s.mute;
  } catch (e) { log('speaker: ' + e.message); }
  $('speaker').classList.remove('hidden');
}

function render() {
  const states = lastStates;
  const s0 = states.get(0);
  const auto = nodes.length > 1 && nodes.includes(0) && isLink(s0);
  const hasLink = nodes.length > 1 && nodes.includes(0) && linkMode(auto);
  log(`node 0 state ${s0 ? JSON.stringify(s0) : 'none'} -> Link ${hasLink ? 'yes' : 'no'} (auto ${auto ? 'yes' : 'no'})`);
  $('linkRow').classList.toggle('hidden', nodes.length < 2);
  $('linkToggle').checked = hasLink;
  const links = hasLink ? [0] : [];
  const bulbs = nodes.filter((n) => !links.includes(n));
  $('hubSub').textContent = links.length ? `Pulse Link · ${bulbs.length} bulbs` : `${bulbs.length} bulb${bulbs.length === 1 ? '' : 's'}`;
  buildLights(bulbs, links.length > 0);
  for (const n of bulbs) { const s = states.get(n); if (s && pct(s) != null) cards.get(n)?.set({ on: s.on, b: pct(s) }); else if (s) cards.get(n)?.set({ on: s.on }); }
  const first = bulbs.map((n) => states.get(n)).find((s) => s && pct(s) != null);
  if (first) cards.get('all')?.set({ on: bulbs.some((n) => states.get(n)?.on), b: pct(first) });
}

function onDisconnected() {
  setStatus('Disconnected', 'bad');
  $('connect').textContent = 'Connect'; $('connect').disabled = false;
  $('refresh').classList.add('hidden');
}

async function start(port) {
  setStatus('Connecting…');
  $('connect').disabled = true;
  try {
    pulse = new Pulse();
    await pulse.connect(port);
    setStatus('Connected', 'ok');
    $('intro').classList.add('hidden');
    $('connect').textContent = 'Disconnect'; $('connect').disabled = false;
    $('refresh').classList.remove('hidden');
    await refresh();
  } catch (e) {
    setStatus('Not connected', 'bad'); $('connect').disabled = false;
    showError(e.name === 'NetworkError'
      ? 'Could not open the bulb. Make sure it is on, paired, and not connected to Home Assistant right now.'
      : e.message);
    log('connect failed: ' + e.message);
    await pulse?.close();
  }
}

$('connect').onclick = async () => {
  if (pulse?.open) { await pulse.close(); onDisconnected(); log('disconnected'); return; }
  try {
    const port = await navigator.serial.requestPort({
      filters: [{ bluetoothServiceClassId: SPP_UUID }],
      allowedBluetoothServiceClassIds: [SPP_UUID],
    });
    await start(port);
  } catch (e) { log('picker: ' + e.name + ' ' + e.message); if (e.name !== 'NotFoundError') showError(e.message); }
};
$('refresh').onclick = () => refresh();
$('linkToggle').onchange = () => { store.set('pulse.link', $('linkToggle').checked ? 'on' : 'off'); render(); };
// Fallback picker: no service filter, in case the Link advertises SPP differently
$('showAll').onclick = async (ev) => {
  ev.preventDefault();
  try {
    const port = await navigator.serial.requestPort({ allowedBluetoothServiceClassIds: [SPP_UUID] });
    log('picked: ' + JSON.stringify(port.getInfo()));
    await start(port);
  } catch (e) { log('picker: ' + e.name + ' ' + e.message); if (e.name !== 'NotFoundError') showError(e.message); }
};

// ---------- boot ----------
if (!('serial' in navigator)) {
  $('unsupported').classList.remove('hidden'); $('intro').classList.add('hidden'); $('connect').disabled = true;
} else {
  navigator.serial.getPorts().then((ports) => { if (ports.length === 1) start(ports[0]); });
}
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
