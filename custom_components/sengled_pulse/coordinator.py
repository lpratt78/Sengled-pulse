from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import PulseClient, PulseError
from .const import DOMAIN
from . import protocol as P

_LOGGER = logging.getLogger(__name__)


@dataclass
class PulseData:
    nodes: list[int] = field(default_factory=lambda: [0])
    lamps: dict[int, P.LampState] = field(default_factory=dict)
    speaker: P.SpeakerState | None = None
    links: set[int] = field(default_factory=set)

    @property
    def bulbs(self) -> list[int]:
        """Light-bearing nodes (excludes the Pulse Link adapter)."""
        return [n for n in self.nodes if n not in self.links]


class PulseCoordinator(DataUpdateCoordinator[PulseData]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: PulseClient, poll: int,
                 link_mode: str = "auto") -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=poll))
        self.client = client
        self._nodes: list[int] | None = None
        self.link_mode = link_mode

    async def _async_update_data(self) -> PulseData:
        data = PulseData()
        errors: list[str] = []
        try:
            if self._nodes is None:
                try:
                    self._nodes = await self.client.nodes()
                except PulseError as err:
                    _LOGGER.debug("Node enumeration failed (%s); assuming single master", err)
                    self._nodes = [0]
            data.nodes = self._nodes
            for node in data.nodes:
                try:
                    data.lamps[node] = await self.client.lamp_state(node)
                except PulseError as err:
                    _LOGGER.debug("Lamp %s query failed: %s", node, err)
                    errors.append(str(err))
            # Pulse Link hub = node 0 with satellites behind it; it has no light of its own.
            if self.link_mode == "on":
                is_link = True
            elif self.link_mode == "off":
                is_link = False
            else:
                s0 = data.lamps.get(0)
                is_link = s0 is None or s0.brightness1 > 100 or s0.brightness2 > 100
                if self.data is not None and 0 in self.data.links:
                    is_link = True
            data.links = {0} if (is_link and len(data.nodes) > 1 and 0 in data.nodes) else set()
            try:
                data.speaker = await self.client.speaker_state(0)
            except PulseError as err:
                _LOGGER.debug("Speaker query failed: %s", err)
                errors.append(str(err))
        except PulseError as err:
            raise UpdateFailed(str(err)) from err
        if not data.lamps and data.speaker is None:
            reason = next((e for e in errors if "connect" in e.lower() or "socket" in e.lower()), None)
            if reason:
                raise UpdateFailed(f"Can't connect to {self.client.target}: {reason}")
            raise UpdateFailed(f"Connected to {self.client.target} but it did not answer ({errors[-1] if errors else 'no reply'})")
        return data
