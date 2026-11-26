from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .entity import PulseEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    coord = entry.runtime_data
    ents: list[LightEntity] = []
    if len(coord.data.nodes) > 1:
        ents.append(PulseLight(coord, None))  # broadcast group
    ents += [PulseLight(coord, n) for n in coord.data.nodes]
    async_add_entities(ents)


def _pct_to_ha(p: int) -> int:
    return max(1, round(p * 255 / 100)) if p else 0


def _ha_to_pct(b: int) -> int:
    return max(1, round(b * 100 / 255))


class PulseLight(PulseEntity, LightEntity):
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, coord, node: int | None) -> None:
        super().__init__(coord, "light_all" if node is None else f"light_{node:08x}", node)
        self._attr_name = "All lights" if node is None else ("Light" if node == 0 else "Light")
        self._dest = P.BROADCAST if node is None else node

    def _state(self) -> P.LampState | None:
        lamps = self.coordinator.data.lamps
        return lamps.get(0 if self.node is None else self.node)

    @property
    def available(self) -> bool:
        return super().available and self._state() is not None

    @property
    def is_on(self) -> bool | None:
        s = self._state()
        return None if s is None else s.on

    @property
    def brightness(self) -> int | None:
        s = self._state()
        if s is None:
            return None
        raw = s.brightness1 if self.node is None else s.brightness2
        if raw > 100:
            raw = s.brightness1 if s.brightness1 <= 100 else s.brightness2
        return _pct_to_ha(raw) if raw <= 100 else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        c = self.coordinator.client
        await c.set_power(True, self._dest)
        pct = None
        if ATTR_BRIGHTNESS in kwargs:
            pct = _ha_to_pct(kwargs[ATTR_BRIGHTNESS])
            await c.set_brightness(pct, self._dest)
        self._optimistic(True, pct)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.client.set_power(False, self._dest)
        self._optimistic(False, None)
        await self.coordinator.async_request_refresh()

    def _optimistic(self, on: bool, pct: int | None) -> None:
        lamps = self.coordinator.data.lamps
        targets = list(lamps) if self.node is None else [self.node]
        for n in targets:
            s = lamps.get(n)
            if s is None:
                continue
            s.on = on
            if pct is not None:
                if self.node is None:
                    s.brightness1 = s.brightness2 = pct
                else:
                    s.brightness2 = pct
        self.coordinator.async_update_listeners()
