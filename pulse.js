// Sengled Pulse protocol over Bluetooth SPP (Web Serial). Byte-for-byte match with the official app.
export const BROADCAST = 0xffffffff;
export const SPP_UUID = '00001101-0000-1000-8000-00805f9b34fb';
const FLAG = 0x7e, ESC = 0x7d, EMPTY = 0xff;

export function frame(len, sub, cmd, dest, params = {}) {
  const d = new Uint8Array(len);
  d[0] = d[len - 1] = FLAG;
  const a = dest >>> 0;
  d[5] = a & 255; d[6] = (a >>> 8) & 255; d[7] = (a >>> 16) & 255; d[8] = (a >>> 24) & 255;
  d[9] = sub; d[11] = cmd;
  for (const [i, v] of Object.entries(params)) d[+i] = v & 255;
  let sum = 0; for (let i = 1; i < len - 3; i++) sum = (sum + d[i]) & 255;
  d[len - 3] = sum;
  const out = [FLAG];
  for (let i = 1; i < len - 1; i++) {
    if (d[i] === ESC) out.push(ESC, 0x5d);
    else if (d[i] === FLAG) out.push(ESC, 0x5e);
    else out.push(d[i]);
  }
  out.push(FLAG);
  return new Uint8Array(out);
}

const clamp = (v) => Math.max(0, Math.min(100, Math.round(v)));
export const cmd = {
  handshake: (dest = 0) => frame(16, 0, 1, dest),
  queryNodes: (dest = 0) => frame(16, 0, 2, dest),
  queryLamp: (dest = 0) => frame(18, 1, 3, dest),
  querySpeaker: (dest = 0) => frame(18, 2, 4, dest),
  power: (on, dest = BROADCAST) => frame(20, 1, 0, dest, { 9: 1, 15: on ? 0 : 1 }),
  brightness: (pct, dest = BROADCAST) => (dest >>> 0) === BROADCAST
    ? frame(20, 1, 1, dest, { 15: clamp(pct), 16: EMPTY })
    : frame(20, 1, 1, dest, { 15: EMPTY, 16: clamp(pct) }),
  volume: (pct, dest = BROADCAST) => frame(20, 2, 3, dest, { 15: clamp(pct), 16: EMPTY }),
  mute: (m, dest = BROADCAST) => frame(19, 2, 2, dest, { 15: m ? 1 : 0 }),
};

export class Deframer {
  constructor() { this.buf = []; this.inFrame = false; }
  feed(chunk) {
    const pkts = [];
    for (const b of chunk) {
      if (b === FLAG) {
        if (this.inFrame && this.buf.length) { pkts.push(Uint8Array.from(this.buf)); this.buf = []; this.inFrame = false; }
        else { this.buf = []; this.inFrame = true; }
        continue;
      }
      if (!this.inFrame) continue;
      const last = this.buf.length - 1;
      if (last >= 0 && this.buf[last] === ESC && (b === 0x5d || b === 0x5e)) this.buf[last] = b === 0x5d ? ESC : FLAG;
      else this.buf.push(b);
      if (this.buf.length > 512) this.buf = [];
    }
    return pkts;
  }
}

const le = (p, s, n) => { let v = 0; for (let i = n - 1; i >= 0; i--) v = v * 256 + p[s + i]; return v; };

export function parse(p) {
  if (p.length < 12) return null;
  const sub = p[8], c = p[10];
  if (sub === 1 && c === 3 && p.length >= 17) return { type: 'lamp', node: le(p, 0, 4), on: p[14] === 0, b1: p[15], b2: p[16] };
  if (sub === 2 && c === 4 && p.length >= 18) return { type: 'speaker', node: le(p, 0, 4), mute: p[16] === 1, volume: p[17] > 100 ? 0 : p[17] };
  if (sub === 0 && c === 2 && p.length >= 18) {
    const n = le(p, 14, 2), nodes = [];
    for (let i = 0; i < n && 20 + 4 * i <= p.length; i++) nodes.push(le(p, 16 + 4 * i, 4));
    return { type: 'nodes', nodes };
  }
  if (sub === 0 && c === 1) return { type: 'handshake', status: p[12] };
  return null;
}

export const hex = (u8) => Array.from(u8, (b) => b.toString(16).padStart(2, '0')).join(' ');
