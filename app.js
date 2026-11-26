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
    if (!power.checked) { power.checked = true; await pulse.send(cmd.power(true, dest)); }
    await pulse.send(cmd.brightness(v, dest));
    if (dest === BROADCAST) syncAll({ on: true, b: v });
    paint();
  });
  bri.oninput = () => { paint(); sendBri(+bri.value); };
  el.set = ({ on, b }) => { if (on != null) power.checked = on; if (b != null && b >= 1 && b <= 100) bri.value = b; paint(); };
  el.dataset.key = key;
  paint();
  return el;
}

const cards = new Map();
function syncAll(state) { for (const [k, c] of cards) if (k !== 'all') c.set(state); }

function buildLights() {
  const box = $('lights'); box.innerHTML = ''; cards.clear();
  if (nodes.length > 1) { const c = lightCard('all', 'All lights', `${nodes.length} bulbs`, BROADCAST); cards.set('all', c); box.append(c); }
  nodes.forEach((n, i) => {
    const label = n === 0 ? (nodes.length > 1 ? 'Master bulb' : 'Light') : `Bulb ${i + 1}`;
    const c = lightCard(n, label, n === 0 ? 'Paired to this phone' : 'Satellite ' + n.toString(16).padStart(8, '0'), n);
    cards.set(n, c); box.append(c);
  });
  box.classList.remove('hidden');
}

const sendVol = throttled((v) => pulse.send(cmd.volume(v)));
$('vol').oninput = () => { $('volVal').textContent = $('vol').value; sendVol(+$('vol').value); };
$('mute').onchange = () => pulse.send(cmd.mute($('mute').checked)).catch((e) => showError(e.message));

async function refresh() {
  showError('');
  try {
    const r = await pulse.nodes(); nodes = r.nodes.length ? r.nodes : [0];
  } catch { nodes = [0]; log('node list: no reply, assuming one bulb'); }
  buildLights();
  for (const n of nodes) {
    try {
      const s = await pulse.lamp(n);
      const b = n === 0 && nodes.length === 1 ? (s.b1 <= 100 ? s.b1 : s.b2) : (s.b2 <= 100 ? s.b2 : s.b1);
      cards.get(n)?.set({ on: s.on, b });
      if (n === 0) cards.get('all')?.set({ on: s.on, b: s.b1 <= 100 ? s.b1 : b });
    } catch (e) { log(`lamp ${n}: ${e.message}`); }
  }
  try {
    const s = await pulse.speaker();
    $('vol').value = s.volume; $('volVal').textContent = s.volume; $('mute').checked = s.mute;
  } catch (e) { log('speaker: ' + e.message); }
  $('speaker').classList.remove('hidden');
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
  } catch (e) { if (e.name !== 'NotFoundError') showError(e.message); }
};
$('refresh').onclick = () => refresh();

// ---------- boot ----------
if (!('serial' in navigator)) {
  $('unsupported').classList.remove('hidden'); $('intro').classList.add('hidden'); $('connect').disabled = true;
} else {
  navigator.serial.getPorts().then((ports) => { if (ports.length === 1) start(ports[0]); });
}
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
