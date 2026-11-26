"""Sengled Pulse wire protocol (reverse-engineered from the official Android app).

Frame (before escaping):
  [0]      0x7E start flag
  [1..4]   source address, little-endian (always 0 = phone/controller)
  [5..8]   destination node address, LE (0 = master bulb, 0xFFFFFFFF = broadcast)
  [9]      subsystem  (0 = system, 1 = lamp, 2 = speaker)
  [11]     command
  [13]     device id (0)
  [15..]   parameters
  [len-3]  checksum = sum(frame[1 .. len-4]) & 0xFF
  [len-1]  0x7E end flag
Bytes between the flags equal to 0x7D / 0x7E are escaped as 7D 5D / 7D 5E.
"""
from __future__ import annotations

from dataclasses import dataclass, field

FLAG = 0x7E
ESC = 0x7D
BROADCAST = 0xFFFFFFFF
MASTER = 0
EMPTY = 0xFF  # "don't change" marker for brightness/volume slots

SUB_SYSTEM, SUB_LAMP, SUB_SPEAKER = 0, 1, 2


def _frame(length: int, sub: int, cmd: int, dest: int, params: dict[int, int] | None = None) -> bytes:
    data = bytearray(length)
    data[0] = data[-1] = FLAG
    dest &= 0xFFFFFFFF
    data[5:9] = dest.to_bytes(4, "little")
    data[9] = sub
    data[11] = cmd
    for idx, val in (params or {}).items():
        data[idx] = val & 0xFF
    data[length - 3] = sum(data[1 : length - 3]) & 0xFF
    out = bytearray([FLAG])
    for b in data[1:-1]:
        if b == ESC:
            out += b"\x7d\x5d"
        elif b == FLAG:
            out += b"\x7d\x5e"
        else:
            out.append(b)
    out.append(FLAG)
    return bytes(out)


# ---- commands -------------------------------------------------------------
def handshake(dest: int = MASTER) -> bytes:
    return _frame(16, SUB_SYSTEM, 1, dest)


def query_enum_slave(dest: int = MASTER) -> bytes:
    return _frame(16, SUB_SYSTEM, 2, dest)


def query_lamp_state(dest: int = MASTER) -> bytes:
    return _frame(18, SUB_LAMP, 3, dest)


def query_speaker_state(dest: int = MASTER) -> bytes:
    return _frame(18, SUB_SPEAKER, 4, dest)


def lamp_on_off(on: bool, dest: int = BROADCAST) -> bytes:
    # 0 = on, 1 = off (yes, inverted)
    return _frame(20, SUB_LAMP, 0, dest, {9: SUB_LAMP, 15: 0 if on else 1})


def lamp_brightness(percent: int, dest: int = BROADCAST) -> bytes:
    """Brightness 0-100. The app uses slot 1 for broadcast and slot 2 for a single node."""
    p = max(0, min(100, int(percent)))
    b1, b2 = (p, EMPTY) if (dest & 0xFFFFFFFF) == BROADCAST else (EMPTY, p)
    return _frame(20, SUB_LAMP, 1, dest, {15: b1, 16: b2})


def sound_volume(percent: int, dest: int = BROADCAST) -> bytes:
    return _frame(20, SUB_SPEAKER, 3, dest, {15: max(0, min(100, int(percent))), 16: EMPTY})


def sound_mute(mute: bool, dest: int = BROADCAST) -> bytes:
    return _frame(19, SUB_SPEAKER, 2, dest, {15: 1 if mute else 0})


def sound_eq(eq: int, dest: int = BROADCAST) -> bytes:
    return _frame(19, SUB_SPEAKER, 1, dest, {15: eq})


# ---- receive side ---------------------------------------------------------
@dataclass
class Deframer:
    """Feed raw bytes; yields unescaped packets (without the 0x7E flags)."""

    _buf: bytearray = field(default_factory=bytearray)
    _in_frame: bool = False

    def feed(self, chunk: bytes) -> list[bytes]:
        pkts: list[bytes] = []
        for b in chunk:
            if b == FLAG:
                if self._in_frame and self._buf:
                    pkts.append(bytes(self._buf))
                    self._buf.clear()
                    self._in_frame = False  # next 7E starts a new frame
                else:
                    self._buf.clear()
                    self._in_frame = True
                continue
            if not self._in_frame:
                continue
            if self._buf and self._buf[-1] == ESC and b in (0x5D, 0x5E):
                self._buf[-1] = ESC if b == 0x5D else FLAG
            else:
                self._buf.append(b)
            if len(self._buf) > 512:
                self._buf.clear()
        return pkts


def _le(d: bytes, start: int, n: int) -> int:
    return int.from_bytes(d[start : start + n], "little")


@dataclass
class LampState:
    node: int
    on: bool
    brightness1: int
    brightness2: int


@dataclass
class SpeakerState:
    node: int
    channel: int
    eq: int
    mute: bool
    volume: int


def parse(pkt: bytes):
    """Return LampState / SpeakerState / ('nodes', [addr,...]) / ('handshake', status) / None."""
    if len(pkt) < 12:
        return None
    sub, cmd = pkt[8], pkt[10]
    if sub == SUB_LAMP and cmd == 3 and len(pkt) >= 17:
        return LampState(_le(pkt, 0, 4), pkt[14] == 0, pkt[15], pkt[16])
    if sub == SUB_SPEAKER and cmd == 4 and len(pkt) >= 18:
        vol = pkt[17]
        return SpeakerState(_le(pkt, 0, 4), pkt[14], pkt[15], pkt[16] == 1, 0 if vol > 100 else vol)
    if sub == SUB_SYSTEM and cmd == 2 and len(pkt) >= 18:
        count = _le(pkt, 14, 2)
        nodes = [_le(pkt, 16 + 4 * i, 4) for i in range(count) if 16 + 4 * i + 4 <= len(pkt)]
        return ("nodes", nodes)
    if sub == SUB_SYSTEM and cmd == 1:
        return ("handshake", pkt[12])
    return None
