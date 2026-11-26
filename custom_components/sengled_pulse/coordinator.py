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
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: PulseClient, poll: int) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=poll))
        self.client = client
        self._nodes: list[int] | None = None

    async def _async_update_data(self) -> PulseData:
        data = PulseData()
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
            # The Pulse Link adapter reports brightness 255/255 (it has no light)
            data.links = {n for n, s in data.lamps.items() if s.brightness1 == 255 and s.brightness2 == 255}
            if self.data is not None:
                data.links |= self.data.links
            try:
                data.speaker = await self.client.speaker_state(0)
            except PulseError as err:
                _LOGGER.debug("Speaker query failed: %s", err)
        except PulseError as err:
            raise UpdateFailed(str(err)) from err
        if not data.lamps and data.speaker is None:
            raise UpdateFailed(f"Bulb at {self.client.target} did not answer")
        return data
