"""Async client for a Sengled Pulse master bulb over Bluetooth RFCOMM (SPP) or a TCP serial bridge."""
from __future__ import annotations

import asyncio
import logging
import socket

from . import protocol as P

_LOGGER = logging.getLogger(__name__)

REPLY_TIMEOUT = 3.0
CMD_GAP = 0.08  # the bulbs drop commands sent back-to-back


class PulseError(Exception):
    pass


class PulseClient:
    def __init__(self, *, mac: str | None = None, channel: int = 1,
                 host: str | None = None, port: int = 0, idle_disconnect: float = 20) -> None:
        self._mac, self._channel, self._host, self._port = mac, channel, host, port
        self._idle = idle_disconnect
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._rx_task: asyncio.Task | None = None
        self._idle_handle: asyncio.TimerHandle | None = None
        self._lock = asyncio.Lock()
        self._waiters: list[tuple[type | str, int | None, asyncio.Future]] = []

    @property
    def target(self) -> str:
        return self._mac if self._mac else f"{self._host}:{self._port}"

    # ---- connection -------------------------------------------------------
    @property
    def connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def _connect(self) -> None:
        if self.connected:
            return
        if self._mac:
            if not hasattr(socket, "AF_BLUETOOTH"):
                raise PulseError("This Python build has no Bluetooth socket support; use the TCP bridge option")
            sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
            sock.setblocking(False)
            loop = asyncio.get_running_loop()
            try:
                await asyncio.wait_for(loop.sock_connect(sock, (self._mac, self._channel)), 10)
            except asyncio.TimeoutError as err:
                sock.close()
                raise PulseError(f"RFCOMM connect to {self._mac} ch {self._channel} timed out "
                                 "(out of range, not paired with this host, or busy with another device)") from err
            except Exception as err:
                sock.close()
                raise PulseError(f"RFCOMM connect to {self._mac} ch {self._channel} failed: {err!r}") from err
            self._reader, self._writer = await asyncio.open_connection(sock=sock)
        else:
            try:
                self._reader, self._writer = await asyncio.wait_for(
                    asyncio.open_connection(self._host, self._port), 10)
            except Exception as err:
                raise PulseError(f"TCP connect to {self._host}:{self._port} failed: {err}") from err
        self._rx_task = asyncio.create_task(self._rx_loop())
        _LOGGER.debug("Connected to %s", self.target)

    async def close(self) -> None:
        if self._idle_handle:
            self._idle_handle.cancel()
            self._idle_handle = None
        if self._rx_task:
            self._rx_task.cancel()
            self._rx_task = None
        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:  # noqa: BLE001
                pass
        self._reader = self._writer = None

    def _touch(self) -> None:
        if self._idle_handle:
            self._idle_handle.cancel()
        if self._idle > 0:
            loop = asyncio.get_running_loop()
            self._idle_handle = loop.call_later(self._idle, lambda: asyncio.ensure_future(self._idle_close()))

    async def _idle_close(self) -> None:
        async with self._lock:
            await self.close()
            _LOGGER.debug("Idle disconnect from %s", self.target)

    async def _rx_loop(self) -> None:
        deframer = P.Deframer()
        try:
            while self._reader:
                chunk = await self._reader.read(256)
                if not chunk:
                    break
                for pkt in deframer.feed(chunk):
                    _LOGGER.debug("RX %s", pkt.hex())
                    self._dispatch(P.parse(pkt))
        except asyncio.CancelledError:
            return
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("RX loop ended: %s", err)
        self._writer = None

    def _dispatch(self, msg) -> None:
        if msg is None:
            return
        kind = msg[0] if isinstance(msg, tuple) else type(msg)
        node = getattr(msg, "node", None)
        for w in list(self._waiters):
            wkind, wnode, fut = w
            if wkind == kind and (wnode is None or wnode == node or wnode == 0) and not fut.done():
                fut.set_result(msg)
                self._waiters.remove(w)
                return

    # ---- send -------------------------------------------------------------
    async def _send(self, frame: bytes, expect: tuple[type | str, int | None] | None = None):
        async with self._lock:
            for attempt in (1, 2):
                try:
                    await self._connect()
                    fut = None
                    if expect:
                        fut = asyncio.get_running_loop().create_future()
                        self._waiters.append((expect[0], expect[1], fut))
                    _LOGGER.debug("TX %s", frame.hex())
                    self._writer.write(frame)
                    await self._writer.drain()
                    await asyncio.sleep(CMD_GAP)
                    self._touch()
                    if fut is None:
                        return None
                    try:
                        return await asyncio.wait_for(fut, REPLY_TIMEOUT)
                    finally:
                        self._waiters[:] = [w for w in self._waiters if w[2] is not fut]
                except asyncio.TimeoutError as err:
                    raise PulseError("connected, but no reply to query") from err
                except (OSError, PulseError, AttributeError) as err:
                    await self.close()
                    if attempt == 2:
                        raise PulseError(str(err)) from err

    # ---- API --------------------------------------------------------------
    async def nodes(self) -> list[int]:
        msg = await self._send(P.query_enum_slave(), ("nodes", None))
        return msg[1] if msg and msg[1] else [0]

    async def lamp_state(self, node: int = 0) -> P.LampState:
        return await self._send(P.query_lamp_state(node), (P.LampState, node))

    async def speaker_state(self, node: int = 0) -> P.SpeakerState:
        return await self._send(P.query_speaker_state(node), (P.SpeakerState, node))

    async def set_power(self, on: bool, node: int = P.BROADCAST) -> None:
        await self._send(P.lamp_on_off(on, node))

    async def set_brightness(self, percent: int, node: int = P.BROADCAST) -> None:
        await self._send(P.lamp_brightness(percent, node))

    async def set_volume(self, percent: int, node: int = P.BROADCAST) -> None:
        await self._send(P.sound_volume(percent, node))

    async def set_mute(self, mute: bool, node: int = P.BROADCAST) -> None:
        await self._send(P.sound_mute(mute, node))
