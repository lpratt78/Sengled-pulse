from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .entity import PulseEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([PulseVolume(entry.runtime_data)])


class PulseVolume(PulseEntity, NumberEntity):
    _attr_name = "Speaker volume"
    _attr_icon = "mdi:volume-high"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coord) -> None:
        super().__init__(coord, "volume", 0)

    @property
    def native_value(self) -> float | None:
        s = self.coordinator.data.speaker
        return None if s is None else s.volume

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.client.set_volume(int(value), P.BROADCAST)
        if self.coordinator.data.speaker:
            self.coordinator.data.speaker.volume = int(value)
            self.coordinator.async_update_listeners()
        await self.coordinator.async_request_refresh()
