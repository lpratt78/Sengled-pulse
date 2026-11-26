from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .entity import PulseEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([PulseMute(entry.runtime_data)])


class PulseMute(PulseEntity, SwitchEntity):
    _attr_name = "Speaker mute"
    _attr_icon = "mdi:volume-off"

    def __init__(self, coord) -> None:
        super().__init__(coord, "mute", 0)

    @property
    def is_on(self) -> bool | None:
        s = self.coordinator.data.speaker
        return None if s is None else s.mute

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.client.set_mute(True, P.BROADCAST)
        self._set(True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.client.set_mute(False, P.BROADCAST)
        self._set(False)
        await self.coordinator.async_request_refresh()

    def _set(self, mute: bool) -> None:
        if self.coordinator.data.speaker:
            self.coordinator.data.speaker.mute = mute
            self.coordinator.async_update_listeners()
